use std::time::Duration;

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
        .invoke_handler(tauri::generate_handler![get_readiness, local_api_request])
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
