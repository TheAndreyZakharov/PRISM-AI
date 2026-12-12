fn main() {
    // Tauri embeds the development Dock icon and the default window icon in the executable.
    println!("cargo:rerun-if-changed=icons/icon.icns");
    println!("cargo:rerun-if-changed=icons/icon.png");

    let manifest = tauri_build::AppManifest::new().commands(&[
        "get_readiness",
        "local_api_request",
        "select_import_files",
        "save_document_copy",
        "save_analytics_report",
    ]);
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(manifest))
        .expect("Could not build PRISM-AI");
}
