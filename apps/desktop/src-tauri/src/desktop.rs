use std::time::Duration;
use tauri_plugin_dialog::DialogExt;
use tokio::io::AsyncWriteExt;

use crate::{cloudflare_env, credentials, runtime};

pub(crate) fn local_client() -> Result<reqwest::Client, &'static str> {
    reqwest::Client::builder()
        .no_proxy()
        .redirect(reqwest::redirect::Policy::none())
        .timeout(Duration::from_secs(15))
        .build()
        .map_err(|_| "api_client_unavailable")
}

pub(crate) fn api_port() -> Result<u16, &'static str> {
    runtime::port()
}

#[tauri::command]
async fn get_readiness() -> Result<serde_json::Value, &'static str> {
    let port = api_port()?;
    let response = local_client()?
        .get(format!("http://127.0.0.1:{port}/ready"))
        .timeout(Duration::from_secs(3))
        .send()
        .await
        .map_err(|_| "api_unreachable")?;
    if response.status() != reqwest::StatusCode::OK
        && response.status() != reqwest::StatusCode::SERVICE_UNAVAILABLE
    {
        return Err("api_unexpected_status");
    }
    response.json().await.map_err(|_| "api_invalid_readiness")
}

fn api_path_allowed(path: &str) -> bool {
    path.strip_prefix("/v1/").is_some_and(|suffix| {
        suffix.split('/').all(|segment| {
            !segment.is_empty()
                && segment
                    .bytes()
                    .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_'))
        })
    })
}

#[tauri::command]
async fn select_import_files(
    app: tauri::AppHandle,
    kind: String,
    vacancy_id: Option<String>,
    idempotency_key: String,
) -> Result<Option<serde_json::Value>, &'static str> {
    let extensions = match kind.as_str() {
        "resume" => &["pdf", "docx", "txt"][..],
        "vacancy_table" => &["csv", "xlsx"][..],
        "vacancy_text" => &["txt"][..],
        _ => return Err("import_invalid_kind"),
    };
    let files = app
        .dialog()
        .file()
        .set_title("Выберите файлы для импорта")
        .add_filter("Документы", extensions)
        .blocking_pick_files();
    let Some(files) = files else {
        return Ok(None);
    };
    if files.is_empty() || files.len() > 20 {
        return Err("import_file_count");
    }

    let mut form = reqwest::multipart::Form::new().text("kind", kind);
    if let Some(id) = vacancy_id {
        form = form.text("vacancy_id", id);
    }
    let mut total = 0u64;
    for file in files {
        let path = file.into_path().map_err(|_| "import_file_unavailable")?;
        let metadata = path.metadata().map_err(|_| "import_file_unavailable")?;
        if !metadata.is_file() {
            return Err("import_file_unavailable");
        }
        total = total
            .checked_add(metadata.len())
            .ok_or("import_batch_size")?;
        if total > 100_000_000 {
            return Err("import_batch_size");
        }
        let part = reqwest::multipart::Part::file(path)
            .await
            .map_err(|_| "import_file_unavailable")?;
        form = form.part("files", part);
    }
    let port = api_port()?;
    let token = runtime::token()?;
    let response = local_client()?
        .post(format!("http://127.0.0.1:{port}/v1/imports"))
        .timeout(Duration::from_secs(90))
        .bearer_auth(token)
        .header("Idempotency-Key", idempotency_key)
        .multipart(form)
        .send()
        .await
        .map_err(|_| "api_unreachable")?;
    let status = response.status().as_u16();
    let body: serde_json::Value = response.json().await.map_err(|_| "api_invalid_response")?;
    Ok(Some(serde_json::json!({"status": status, "body": body})))
}

#[tauri::command]
async fn save_document_copy(
    app: tauri::AppHandle,
    document_id: String,
    suggested_name: String,
) -> Result<bool, &'static str> {
    let path = format!("/v1/documents/{document_id}/content");
    if !api_path_allowed(&path) || document_id.contains('/') {
        return Err("api_invalid_path");
    }
    let port = api_port()?;
    let token = runtime::token()?;
    let response = local_client()?
        .get(format!("http://127.0.0.1:{port}{path}"))
        .bearer_auth(token)
        .send()
        .await
        .map_err(|_| "api_unreachable")?;
    if !response.status().is_success()
        || !response
            .content_length()
            .is_some_and(|size| (1..=20_000_000).contains(&size))
    {
        return Err("import_file_unavailable");
    }
    let data = response
        .bytes()
        .await
        .map_err(|_| "import_file_unavailable")?;
    save_bytes(app, "Сохранить копию оригинала", suggested_name, data).await
}

async fn save_bytes(
    app: tauri::AppHandle,
    title: &str,
    suggested_name: String,
    data: impl AsRef<[u8]> + Send + 'static,
) -> Result<bool, &'static str> {
    let name: String = suggested_name
        .chars()
        .filter(|character| !character.is_control() && !matches!(character, '/' | '\\' | ':'))
        .take(180)
        .collect();
    let destination = app
        .dialog()
        .file()
        .set_title(title)
        .set_file_name(if name.is_empty() {
            "Документ"
        } else {
            &name
        })
        .blocking_save_file();
    let Some(destination) = destination else {
        return Ok(false);
    };
    let destination = destination
        .into_path()
        .map_err(|_| "import_file_unavailable")?;
    tauri::async_runtime::spawn_blocking(move || std::fs::write(destination, data))
        .await
        .map_err(|_| "import_file_unavailable")?
        .map_err(|_| "import_file_unavailable")?;
    Ok(true)
}

#[tauri::command]
async fn save_analytics_report(
    app: tauri::AppHandle,
    format: String,
    query: serde_json::Value,
    title: String,
    page: u16,
    chart_group: Option<String>,
) -> Result<bool, &'static str> {
    if !matches!(format.as_str(), "csv" | "pdf" | "png") || title.len() > 480 || page > 1000 {
        return Err("invalid_report");
    }
    let query = query.to_string();
    if query.len() > 8192 {
        return Err("invalid_report");
    }
    let port = api_port()?;
    let token = runtime::token()?;
    let mut url = reqwest::Url::parse(&format!("http://127.0.0.1:{port}/v1/analytics/export"))
        .map_err(|_| "invalid_report")?;
    url.query_pairs_mut()
        .append_pair("format", &format)
        .append_pair("query", &query)
        .append_pair("title", &title)
        .append_pair("page", &page.to_string());
    if let Some(group) = chart_group {
        if group.is_empty() || group.len() > 320 {
            return Err("invalid_report");
        }
        url.query_pairs_mut().append_pair("chart_group", &group);
    }
    let response = local_client()?
        .get(url)
        .timeout(Duration::from_secs(90))
        .bearer_auth(token)
        .send()
        .await
        .map_err(|_| "api_unreachable")?;
    if !response.status().is_success()
        || !response
            .content_length()
            .is_some_and(|size| (1..=20_000_000).contains(&size))
    {
        return Err("report_unavailable");
    }
    let data = response.bytes().await.map_err(|_| "report_unavailable")?;
    save_bytes(
        app,
        "Сохранить отчёт",
        format!("PRISM-AI-отчёт.{format}"),
        data,
    )
    .await
}

#[tauri::command]
async fn select_restore_file(
    app: tauri::AppHandle,
    idempotency_key: String,
) -> Result<Option<serde_json::Value>, &'static str> {
    let file = app
        .dialog()
        .file()
        .set_title("Выберите зашифрованную резервную копию")
        .add_filter("Копия PRISM-AI", &["prism-backup"])
        .blocking_pick_file();
    let Some(file) = file else {
        return Ok(None);
    };
    let path = file.into_path().map_err(|_| "restore_file_unavailable")?;
    let file = tokio::fs::File::open(path)
        .await
        .map_err(|_| "restore_file_unavailable")?;
    let metadata = file
        .metadata()
        .await
        .map_err(|_| "restore_file_unavailable")?;
    if !metadata.is_file() || !(1..=8_000_000_100).contains(&metadata.len()) {
        return Err("restore_file_unavailable");
    }
    let port = api_port()?;
    let token = runtime::token()?;
    let response = local_client()?
        .post(format!("http://127.0.0.1:{port}/v1/storage/restore-files"))
        .timeout(Duration::from_secs(900))
        .bearer_auth(token)
        .header("Content-Type", "application/octet-stream")
        .header("Content-Length", metadata.len())
        .header("Idempotency-Key", idempotency_key)
        .body(file)
        .send()
        .await
        .map_err(|_| "api_unreachable")?;
    let status = response.status().as_u16();
    let body: serde_json::Value = response.json().await.map_err(|_| "api_invalid_response")?;
    Ok(Some(serde_json::json!({"status": status, "body": body})))
}

#[tauri::command]
async fn save_profile_backup(app: tauri::AppHandle, job_id: String) -> Result<bool, &'static str> {
    if job_id.contains('/') {
        return Err("api_invalid_path");
    }
    download_storage_package(
        app,
        format!("/v1/storage/backups/{job_id}/download"),
        "Сохранить зашифрованную резервную копию",
        format!("PRISM-AI-{job_id}.prism-backup"),
    )
    .await
}

#[tauri::command]
async fn save_selection_export(
    app: tauri::AppHandle,
    job_id: String,
) -> Result<bool, &'static str> {
    if job_id.contains('/') {
        return Err("api_invalid_path");
    }
    download_storage_package(
        app,
        format!("/v1/exports/{job_id}/download"),
        "Сохранить выгрузку записей",
        format!("PRISM-AI-{job_id}.zip"),
    )
    .await
}

async fn download_storage_package(
    app: tauri::AppHandle,
    path: String,
    title: &str,
    filename: String,
) -> Result<bool, &'static str> {
    if !api_path_allowed(&path) {
        return Err("api_invalid_path");
    }
    let port = api_port()?;
    let token = runtime::token()?;
    let mut response = local_client()?
        .get(format!("http://127.0.0.1:{port}{path}"))
        .timeout(Duration::from_secs(900))
        .bearer_auth(token)
        .send()
        .await
        .map_err(|_| "api_unreachable")?;
    let size = response
        .content_length()
        .filter(|size| (1..=8_000_000_100).contains(size))
        .ok_or("backup_unavailable")?;
    if !response.status().is_success() {
        return Err("backup_unavailable");
    }
    let destination = app
        .dialog()
        .file()
        .set_title(title)
        .set_file_name(filename)
        .blocking_save_file();
    let Some(destination) = destination else {
        return Ok(false);
    };
    let destination = destination.into_path().map_err(|_| "backup_unavailable")?;
    let parent = destination.parent().ok_or("backup_unavailable")?;
    let staging = tempfile::NamedTempFile::new_in(parent).map_err(|_| "backup_unavailable")?;
    let mut output = tokio::fs::File::from_std(staging.reopen().map_err(|_| "backup_unavailable")?);
    let mut copied = 0u64;
    while let Some(chunk) = response.chunk().await.map_err(|_| "backup_unavailable")? {
        copied += chunk.len() as u64;
        if copied > size {
            return Err("backup_unavailable");
        }
        output
            .write_all(&chunk)
            .await
            .map_err(|_| "backup_unavailable")?;
    }
    if copied != size {
        return Err("backup_unavailable");
    }
    output.sync_all().await.map_err(|_| "backup_unavailable")?;
    drop(output);
    staging
        .persist(destination)
        .map_err(|_| "backup_unavailable")?;
    Ok(true)
}

#[tauri::command]
async fn restart_with_profile(app: tauri::AppHandle, job_id: String) -> Result<(), &'static str> {
    let path = format!("/v1/jobs/{job_id}");
    if !api_path_allowed(&path) || job_id.contains('/') {
        return Err("api_invalid_path");
    }
    let port = api_port()?;
    let token = runtime::token()?;
    let response = local_client()?
        .get(format!("http://127.0.0.1:{port}{path}"))
        .bearer_auth(token)
        .send()
        .await
        .map_err(|_| "api_unreachable")?;
    let job: serde_json::Value = response.json().await.map_err(|_| "api_invalid_response")?;
    if job["kind"] != "restore_activate"
        || job["state"] != "completed"
        || job["result"]["restart_required"] != true
    {
        return Err("restore_not_ready");
    }
    if runtime::owns_service() {
        app.request_restart();
    } else {
        app.exit(0);
    }
    Ok(())
}

#[tauri::command]
async fn local_api_request(
    method: String,
    path: String,
    query: Vec<(String, String)>,
    body: Option<serde_json::Value>,
    idempotency_key: Option<String>,
) -> Result<serde_json::Value, &'static str> {
    let method = match method.as_str() {
        "GET" => reqwest::Method::GET,
        "POST" => reqwest::Method::POST,
        "PATCH" => reqwest::Method::PATCH,
        "DELETE" => reqwest::Method::DELETE,
        _ => return Err("api_invalid_method"),
    };
    if !api_path_allowed(&path) {
        return Err("api_invalid_path");
    }
    let port = api_port()?;
    let token = runtime::token()?;
    let mut url = reqwest::Url::parse(&format!("http://127.0.0.1:{port}{path}"))
        .map_err(|_| "api_invalid_path")?;
    if !query.is_empty() {
        url.query_pairs_mut().extend_pairs(query);
    }
    let mut request = local_client()?.request(method, url).bearer_auth(token);
    if path.ends_with("/match") || path.ends_with("/compare") {
        request = request.timeout(Duration::from_secs(60));
    }
    if let Some(body) = body {
        request = request.json(&body);
    }
    if let Some(key) = idempotency_key {
        request = request.header("Idempotency-Key", key);
    }
    let response = request.send().await.map_err(|_| "api_unreachable")?;
    let status = response.status().as_u16();
    let body: serde_json::Value = if status == 204 {
        serde_json::Value::Null
    } else {
        response.json().await.map_err(|_| "api_invalid_response")?
    };
    Ok(serde_json::json!({"status": status, "body": body}))
}

fn market_uuid(value: &str) -> bool {
    value.len() == 36
        && value.bytes().enumerate().all(|(index, byte)| {
            if matches!(index, 8 | 13 | 18 | 23) {
                byte == b'-'
            } else {
                byte.is_ascii_hexdigit()
            }
        })
}

fn market_numeric_id(value: &str) -> bool {
    (1..=20).contains(&value.len()) && value.bytes().all(|byte| byte.is_ascii_digit())
}

fn market_vacancy_url(value: &str) -> Option<reqwest::Url> {
    let url = reqwest::Url::parse(value).ok()?;
    let host = url.host_str()?;
    if url.scheme() != "https"
        || url.port().is_some()
        || !url.username().is_empty()
        || url.password().is_some()
        || url.query().is_some()
        || url.fragment().is_some()
    {
        return None;
    }
    let valid = if matches!(host, "trudvsem.ru" | "www.trudvsem.ru") {
        let (company, identity) = url.path().strip_prefix("/vacancy/card/")?.split_once('/')?;
        (market_numeric_id(company) || market_uuid(company)) && market_uuid(identity)
    } else {
        (host == "hh.ru" || host.ends_with(".hh.ru"))
            && market_numeric_id(url.path().strip_prefix("/vacancy/")?)
    };
    valid.then_some(url)
}

#[tauri::command]
async fn open_market_vacancy(url: String) -> Result<(), &'static str> {
    let url = market_vacancy_url(&url).ok_or("market_invalid_link")?;
    let status = tauri::async_runtime::spawn_blocking(move || {
        std::process::Command::new("/usr/bin/open")
            .arg(url.as_str())
            .status()
    })
    .await
    .map_err(|_| "market_open_failed")?
    .map_err(|_| "market_open_failed")?;
    status.success().then_some(()).ok_or("market_open_failed")
}

pub fn run() {
    let app = tauri::Builder::default()
        .setup(|app| {
            runtime::prepare(app).map_err(std::io::Error::other)?;
            if let Some(path) = std::env::var_os("PRISM_CLOUDFLARE_ENV_FILE") {
                match tauri::async_runtime::block_on(cloudflare_env::import(path.as_ref())) {
                    Ok(()) => println!("PRISM-AI: Cloudflare settings imported into this profile."),
                    Err(error) => eprintln!("PRISM-AI: Cloudflare import failed: {error}"),
                }
            }
            Ok(())
        })
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![
            get_readiness,
            local_api_request,
            open_market_vacancy,
            credentials::integration_secret_status,
            credentials::store_integration_secret,
            credentials::remove_integration_secret,
            credentials::check_integration_connection,
            credentials::explain_cloudflare_forecast,
            credentials::horilla_directory,
            credentials::confirm_horilla_export,
            credentials::create_plane_work_item,
            credentials::open_cloudflare_page,
            select_import_files,
            save_document_copy,
            save_analytics_report,
            select_restore_file,
            save_profile_backup,
            restart_with_profile,
            save_selection_export
        ])
        .build(tauri::generate_context!())
        .expect("Could not run PRISM-AI");
    app.run(|_app, event| {
        if matches!(event, tauri::RunEvent::Exit) {
            runtime::stop();
        }
    });
}

#[cfg(test)]
mod tests {
    use super::{api_path_allowed, market_vacancy_url};

    #[test]
    fn opens_only_https_public_vacancy_links() {
        assert!(market_vacancy_url("https://spb.hh.ru/vacancy/123").is_some());
        assert!(
            market_vacancy_url(
                "https://trudvsem.ru/vacancy/card/123/12345678-1234-4234-8234-123456789abc"
            )
            .is_some()
        );
        for value in [
            "http://hh.ru/vacancy/123",
            "https://hh.ru.example.test/vacancy/123",
            "https://example.test@hh.ru/vacancy/123",
            "https://hh.ru:9443/vacancy/123",
            "https://hh.ru/vacancy/123?next=value",
            "https://hh.ru/resume/123",
            "https://trudvsem.ru.example.test/vacancy/card/123/12345678-1234-4234-8234-123456789abc",
            "https://trudvsem.ru/vacancy/card/123/12345678-1234-4234-8234-123456789abc/path",
            "https://trudvsem.ru/vacancy/card/company/invalid",
        ] {
            assert!(market_vacancy_url(value).is_none());
        }
    }

    #[test]
    fn transport_accepts_only_local_api_path_segments() {
        assert!(api_path_allowed("/v1/jobs/a1-b2/retry"));
        for path in [
            "/ready",
            "//localhost/v1/jobs",
            "/v1/../ready",
            "/v1/%2F",
            "/v1/jobs?extra=1",
        ] {
            assert!(!api_path_allowed(path));
        }
    }
}
