use std::time::Duration;

#[tauri::command]
async fn get_readiness() -> Result<serde_json::Value, &'static str> {
    let port = std::env::var("PRISM_API_PORT")
        .ok()
        .and_then(|value| value.parse::<u16>().ok())
        .filter(|value| *value != 0)
        .ok_or("api_port_unavailable")?;
    let client = reqwest::Client::builder()
        .no_proxy()
        .redirect(reqwest::redirect::Policy::none())
        .timeout(Duration::from_secs(3))
        .build()
        .map_err(|_| "api_client_unavailable")?;
    let response = client
        .get(format!("http://127.0.0.1:{port}/ready"))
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

pub fn run() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![get_readiness])
        .run(tauri::generate_context!())
        .expect("Could not run PRISM-AI");
}
