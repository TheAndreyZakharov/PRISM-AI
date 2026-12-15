use security_framework::passwords::{
    PasswordOptions, delete_generic_password, generic_password, set_generic_password,
};
use serde_json::{Value, json};
use std::time::Duration;

use crate::desktop::{api_port, local_client};
use crate::runtime;

const NOT_FOUND: i32 = -25300;

fn service(provider: &str) -> Result<&'static str, &'static str> {
    match provider {
        "cloudflare" => Ok("com.theandreyzakharov.prismai.cloudflare"),
        "horilla" => Ok("com.theandreyzakharov.prismai.horilla"),
        "plane" => Ok("com.theandreyzakharov.prismai.plane"),
        _ => Err("integration_unknown"),
    }
}

async fn target(provider: &str) -> Result<String, &'static str> {
    let port = api_port()?;
    let session = runtime::token()?;
    let settings: Value = local_client()?
        .get(format!("http://127.0.0.1:{port}/v1/settings"))
        .bearer_auth(session)
        .send()
        .await
        .map_err(|_| "api_unreachable")?
        .error_for_status()
        .map_err(|_| "integration_settings_unavailable")?
        .json()
        .await
        .map_err(|_| "integration_settings_unavailable")?;
    match provider {
        "horilla" => settings["horilla_base_url"].as_str().map(str::to_owned),
        "plane" => settings["plane_base_url"]
            .as_str()
            .zip(settings["plane_workspace_slug"].as_str())
            .zip(settings["plane_project_id"].as_str())
            .map(|((base, workspace), project)| format!("{base}/{workspace}/{project}")),
        "cloudflare" => settings["cloudflare_account_id"]
            .as_str()
            .zip(settings["cloudflare_gateway_id"].as_str())
            .map(|(account, gateway)| format!("{account}/{gateway}")),
        _ => None,
    }
    .ok_or("integration_config_required")
}

async fn read(provider: &str) -> Result<Option<(String, String)>, &'static str> {
    let name = service(provider)?;
    let profile = runtime::profile()?;
    let target = match target(provider).await {
        Ok(target) => target,
        Err("integration_config_required") => return Ok(None),
        Err(error) => return Err(error),
    };
    tauri::async_runtime::spawn_blocking(move || {
        Ok(read_bound(name, &profile, &target)?.map(|token| (target, token)))
    })
    .await
    .map_err(|_| "integration_keychain_unavailable")?
}

fn read_bound(service: &str, profile: &str, target: &str) -> Result<Option<String>, &'static str> {
    let bytes = match generic_password(PasswordOptions::new_generic_password(service, profile)) {
        Ok(secret) => secret,
        Err(error) if error.code() == NOT_FOUND => return Ok(None),
        Err(_) => return Err("integration_keychain_unavailable"),
    };
    let entry: Value =
        serde_json::from_slice(&bytes).map_err(|_| "integration_invalid_keychain_entry")?;
    Ok(entry["target"]
        .as_str()
        .filter(|saved| *saved == target)
        .and_then(|_| entry["credential"].as_str().map(str::to_owned)))
}

pub(crate) fn validate_token(token: &str) -> Result<(), &'static str> {
    if !(8..=8192).contains(&token.len()) || !token.bytes().all(|byte| byte.is_ascii_graphic()) {
        return Err("integration_invalid_token");
    }
    Ok(())
}

fn store_bound(
    service: &str,
    profile: &str,
    target: &str,
    token: &str,
) -> Result<(), &'static str> {
    validate_token(token)?;
    let bytes = serde_json::to_vec(&json!({"target": target, "credential": token}))
        .map_err(|_| "integration_invalid_token")?;
    set_generic_password(service, profile, &bytes).map_err(|_| "integration_keychain_unavailable")
}

fn remove_bound(service: &str, profile: &str) -> Result<(), &'static str> {
    match delete_generic_password(service, profile) {
        Ok(()) => Ok(()),
        Err(error) if error.code() == NOT_FOUND => Ok(()),
        Err(_) => Err("integration_keychain_unavailable"),
    }
}

#[tauri::command]
pub async fn integration_secret_status(provider: String) -> Result<bool, &'static str> {
    Ok(read(&provider).await?.is_some())
}

#[tauri::command]
pub async fn store_integration_secret(provider: String, token: String) -> Result<(), &'static str> {
    let name = service(&provider)?;
    let profile = runtime::profile()?;
    let target = target(&provider).await?;
    tauri::async_runtime::spawn_blocking(move || store_bound(name, &profile, &target, &token))
        .await
        .map_err(|_| "integration_keychain_unavailable")?
}

#[tauri::command]
pub async fn remove_integration_secret(provider: String) -> Result<(), &'static str> {
    let name = service(&provider)?;
    let profile = runtime::profile()?;
    tauri::async_runtime::spawn_blocking(move || remove_bound(name, &profile))
        .await
        .map_err(|_| "integration_keychain_unavailable")?
}

async fn request(
    provider: &str,
    path: &str,
    body: Option<Value>,
    key: Option<&str>,
) -> Result<Value, &'static str> {
    let (target, secret) = read(provider).await?.ok_or("integration_secret_required")?;
    let port = api_port()?;
    let session = runtime::token()?;
    let mut authorization = reqwest::header::HeaderValue::from_str(&format!("Bearer {secret}"))
        .map_err(|_| "integration_invalid_token")?;
    authorization.set_sensitive(true);
    let mut query = local_client()?
        .post(format!("http://127.0.0.1:{port}{path}"))
        .timeout(Duration::from_secs(25))
        .bearer_auth(session)
        .header("X-PRISM-Integration-Authorization", authorization)
        .header("X-PRISM-Integration-Target", target);
    if let Some(body) = body {
        query = query.json(&body);
    }
    if let Some(key) = key {
        query = query.header("Idempotency-Key", key);
    }
    let response = query.send().await.map_err(|_| "api_unreachable")?;
    let status = response.status().as_u16();
    let body: Value = response.json().await.map_err(|_| "api_invalid_response")?;
    Ok(json!({"status": status, "body": body}))
}

#[tauri::command]
pub async fn check_integration_connection(
    provider: String,
    confirm_gateway_privacy: Option<bool>,
) -> Result<Value, &'static str> {
    let path = match provider.as_str() {
        "cloudflare" => "/v1/integrations/cloudflare/check",
        "horilla" => "/v1/integrations/horilla/check",
        "plane" => "/v1/integrations/plane/check",
        _ => return Err("integration_unknown"),
    };
    let body = (provider == "cloudflare")
        .then(|| json!({"confirm_gateway_privacy": confirm_gateway_privacy.unwrap_or(false)}));
    request(&provider, path, body, None).await
}

#[tauri::command]
pub async fn explain_cloudflare_forecast(
    application_id: String,
    forecast_id: String,
    idempotency_key: String,
) -> Result<Value, &'static str> {
    request(
        "cloudflare",
        "/v1/integrations/cloudflare/explain",
        Some(json!({
            "application_id": application_id,
            "forecast_id": forecast_id,
            "confirm_preview": true,
        })),
        Some(&idempotency_key),
    )
    .await
}

#[tauri::command]
pub async fn horilla_directory() -> Result<Value, &'static str> {
    request("horilla", "/v1/integrations/horilla/directory", None, None).await
}

#[tauri::command]
pub async fn confirm_horilla_export(
    body: Value,
    idempotency_key: String,
) -> Result<Value, &'static str> {
    request(
        "horilla",
        "/v1/integrations/horilla/exports",
        Some(body),
        Some(&idempotency_key),
    )
    .await
}

#[tauri::command]
pub async fn create_plane_work_item(
    body: Value,
    idempotency_key: String,
) -> Result<Value, &'static str> {
    request(
        "plane",
        "/v1/integrations/plane/work-items",
        Some(body),
        Some(&idempotency_key),
    )
    .await
}

#[tauri::command]
pub async fn open_cloudflare_page(page: String) -> Result<(), &'static str> {
    let url = match page.as_str() {
        "gateway" => "https://dash.cloudflare.com/?to=/:account/ai/ai-gateway",
        "logging" => "https://developers.cloudflare.com/ai-gateway/observability/logging/",
        _ => return Err("integration_open_failed"),
    };
    let status = tauri::async_runtime::spawn_blocking(move || {
        std::process::Command::new("/usr/bin/open")
            .arg(url)
            .status()
    })
    .await
    .map_err(|_| "integration_open_failed")?
    .map_err(|_| "integration_open_failed")?;
    status
        .success()
        .then_some(())
        .ok_or("integration_open_failed")
}

#[cfg(test)]
mod tests {
    use super::{read_bound, remove_bound, store_bound};

    #[test]
    #[ignore = "Requires access to the current macOS Keychain"]
    fn synthetic_keychain_entry_round_trip_and_destination_binding() {
        let directory = tempfile::tempdir().unwrap();
        let account = directory.path().to_str().unwrap();
        let service = "com.theandreyzakharov.prismai.synthetic-tests";
        let value = format!(
            "fixture-{}",
            directory.path().file_name().unwrap().to_string_lossy()
        );
        let original = "http://127.0.0.1:18580";
        assert!(read_bound(service, account, original).unwrap().is_none());
        store_bound(service, account, original, &value).unwrap();
        let actual = read_bound(service, account, original);
        let other = read_bound(service, account, "http://127.0.0.1:18581");
        remove_bound(service, account).unwrap();
        assert!(actual.unwrap().is_some_and(|secret| secret == value));
        assert!(other.unwrap().is_none());
        assert!(read_bound(service, account, original).unwrap().is_none());
    }
}
