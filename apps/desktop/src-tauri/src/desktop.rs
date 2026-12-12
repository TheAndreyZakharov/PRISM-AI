use std::time::Duration;
use tauri_plugin_dialog::DialogExt;

fn local_client() -> Result<reqwest::Client, &'static str> {
    reqwest::Client::builder()
        .no_proxy()
        .redirect(reqwest::redirect::Policy::none())
        .timeout(Duration::from_secs(15))
        .build()
        .map_err(|_| "api_client_unavailable")
}

fn api_port() -> Result<u16, &'static str> {
    std::env::var("PRISM_API_PORT")
        .ok()
        .and_then(|value| value.parse::<u16>().ok())
        .filter(|value| *value != 0)
        .ok_or("api_port_unavailable")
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
    let token = std::env::var("PRISM_API_SESSION").map_err(|_| "api_session_unavailable")?;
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
    let token = std::env::var("PRISM_API_SESSION").map_err(|_| "api_session_unavailable")?;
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
) -> Result<bool, &'static str> {
    if !matches!(format.as_str(), "csv" | "pdf" | "png") || title.len() > 480 || page > 1000 {
        return Err("invalid_report");
    }
    let query = query.to_string();
    if query.len() > 8192 {
        return Err("invalid_report");
    }
    let port = api_port()?;
    let token = std::env::var("PRISM_API_SESSION").map_err(|_| "api_session_unavailable")?;
    let mut url = reqwest::Url::parse(&format!("http://127.0.0.1:{port}/v1/analytics/export"))
        .map_err(|_| "invalid_report")?;
    url.query_pairs_mut()
        .append_pair("format", &format)
        .append_pair("query", &query)
        .append_pair("title", &title)
        .append_pair("page", &page.to_string());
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
    let token = std::env::var("PRISM_API_SESSION").map_err(|_| "api_session_unavailable")?;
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

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![
            get_readiness,
            local_api_request,
            select_import_files,
            save_document_copy,
            save_analytics_report
        ])
        .run(tauri::generate_context!())
        .expect("Could not run PRISM-AI");
}

#[cfg(test)]
mod tests {
    use super::api_path_allowed;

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
