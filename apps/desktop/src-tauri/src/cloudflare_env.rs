use std::{
    fs::{self, File},
    io::Read,
    os::unix::fs::PermissionsExt,
    path::Path,
    time::{SystemTime, UNIX_EPOCH},
};

use serde_json::json;

use crate::{credentials, desktop, runtime};

const MAX_FILE_BYTES: u64 = 16 * 1024;

struct CloudflareConfig<'a> {
    account: &'a str,
    gateway: &'a str,
    token: &'a str,
}

fn valid_id(value: &str) -> bool {
    (1..=100).contains(&value.len())
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || byte == b'_' || byte == b'-')
}

fn parse(contents: &str) -> Result<CloudflareConfig<'_>, &'static str> {
    let mut account = None;
    let mut gateway = None;
    let mut token = None;
    for line in contents.lines().map(str::trim) {
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let (key, value) = line
            .split_once('=')
            .ok_or("Expected KEY=value in .env.local.")?;
        let entry = match key.trim() {
            "CLOUDFLARE_ACCOUNT_ID" => &mut account,
            "CLOUDFLARE_GATEWAY_ID" => &mut gateway,
            "CLOUDFLARE_API_TOKEN" => &mut token,
            _ => continue,
        };
        let value = value.trim();
        let value = match value.chars().next() {
            Some(quote @ ('"' | '\'')) => value[1..]
                .strip_suffix(quote)
                .ok_or("Close quoted values in .env.local.")?,
            _ => value,
        };
        if entry.replace(value).is_some() {
            return Err("Declare each Cloudflare variable only once.");
        }
    }

    let account = account
        .filter(|value| valid_id(value))
        .ok_or("Set a valid CLOUDFLARE_ACCOUNT_ID.")?;
    let gateway = gateway
        .filter(|value| !value.is_empty())
        .unwrap_or("default");
    if !valid_id(gateway) {
        return Err("Set a valid CLOUDFLARE_GATEWAY_ID.");
    }
    let token = token.ok_or("Set CLOUDFLARE_API_TOKEN.")?;
    credentials::validate_token(token).map_err(|_| "Set a valid CLOUDFLARE_API_TOKEN.")?;
    Ok(CloudflareConfig {
        account,
        gateway,
        token,
    })
}

fn read_file(path: &Path) -> Result<String, &'static str> {
    let metadata = fs::symlink_metadata(path).map_err(|_| "Could not open .env.local.")?;
    if path.file_name().is_none_or(|name| name != ".env.local") || !metadata.is_file() {
        return Err("Use a regular .env.local file.");
    }
    if metadata.permissions().mode() & 0o077 != 0 {
        return Err("Set file permissions to 600 on .env.local.");
    }
    let mut contents = String::new();
    let length = File::open(path)
        .and_then(|file| file.take(MAX_FILE_BYTES + 1).read_to_string(&mut contents))
        .map_err(|_| "Could not read .env.local as UTF-8.")?;
    if (length as u64) > MAX_FILE_BYTES {
        return Err(".env.local exceeds 16 KiB.");
    }
    Ok(contents)
}

pub async fn import(path: &Path) -> Result<(), &'static str> {
    let contents = read_file(path)?;
    let config = parse(&contents)?;
    let port = desktop::api_port()?;
    let session = runtime::token()?;
    let timestamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(|_| "Could not create a local settings request.")?
        .as_nanos();
    let request_key = format!("cloudflare-file-{}-{timestamp}", std::process::id());
    desktop::local_client()?
        .patch(format!("http://127.0.0.1:{port}/v1/settings"))
        .bearer_auth(session)
        .header("Idempotency-Key", request_key)
        .json(&json!({
            "cloudflare_account_id": config.account,
            "cloudflare_gateway_id": config.gateway,
        }))
        .send()
        .await
        .and_then(reqwest::Response::error_for_status)
        .map_err(|_| "Could not save the account and gateway in the local profile.")?;

    credentials::store_integration_secret("cloudflare".to_owned(), config.token.to_owned())
        .await
        .map_err(|_| "The account and gateway were saved. Retry the import after checking Keychain access.")
}

#[cfg(test)]
mod tests {
    use super::{parse, read_file};

    #[test]
    fn parses_quoted_values_and_defaults_the_gateway() {
        let fixture = format!("test-token-{}", std::process::id());
        let contents = format!(
            "# local fixture\r\nCLOUDFLARE_ACCOUNT_ID='fixture-account'\r\n\
             CLOUDFLARE_API_TOKEN=\"{fixture}\"\r\nCLOUDFLARE_GATEWAY_ID=\r\nOTHER=ignored"
        );
        let config = parse(&contents).unwrap_or_else(|error| panic!("{error}"));
        assert_eq!(config.account, "fixture-account");
        assert_eq!(config.gateway, "default");
        assert!(config.token == fixture);
    }

    #[test]
    fn rejects_missing_duplicate_and_invalid_fields() {
        let fixture = format!("test-token-{}", std::process::id());
        let config = format!("CLOUDFLARE_ACCOUNT_ID=fixture\nCLOUDFLARE_API_TOKEN={fixture}");
        assert!(parse("CLOUDFLARE_ACCOUNT_ID=fixture").is_err());
        assert!(parse(&format!("{config}\nCLOUDFLARE_ACCOUNT_ID=repeated")).is_err());
        assert!(parse(&format!("{config}\nCLOUDFLARE_GATEWAY_ID=a/b")).is_err());
        assert!(parse(&format!("{config}\nunexpected line")).is_err());
        assert!(parse(&format!("{config} with-space")).is_err());
    }

    #[test]
    fn reads_only_a_private_regular_file() {
        use std::{
            fs,
            os::unix::fs::{PermissionsExt, symlink},
        };

        let directory = tempfile::tempdir().unwrap();
        let source = directory.path().join("fixture");
        let file = directory.path().join(".env.local");
        fs::write(&source, "# local fixture").unwrap();
        symlink(&source, &file).unwrap();
        assert!(read_file(&file).is_err());

        fs::remove_file(&file).unwrap();
        fs::rename(&source, &file).unwrap();
        fs::set_permissions(&file, fs::Permissions::from_mode(0o644)).unwrap();
        assert!(read_file(&file).is_err());
        fs::set_permissions(&file, fs::Permissions::from_mode(0o600)).unwrap();
        assert_eq!(read_file(&file).unwrap(), "# local fixture");
    }
}
