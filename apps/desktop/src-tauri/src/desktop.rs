pub fn run() {
    tauri::Builder::default()
        .run(tauri::generate_context!())
        .expect("Could not run PRISM-AI");
}
