fn main() {
    // Tauri embeds the development Dock icon and the default window icon in the executable.
    println!("cargo:rerun-if-changed=icons/icon.icns");
    println!("cargo:rerun-if-changed=icons/icon.png");

    let manifest = tauri_build::AppManifest::new().commands(&[
        "get_readiness",
        "local_api_request",
        "open_market_vacancy",
        "integration_secret_status",
        "store_integration_secret",
        "remove_integration_secret",
        "check_integration_connection",
        "explain_cloudflare_forecast",
        "horilla_directory",
        "confirm_horilla_export",
        "open_cloudflare_page",
        "select_import_files",
        "save_document_copy",
        "save_analytics_report",
        "select_restore_file",
        "save_profile_backup",
        "restart_with_profile",
        "save_selection_export",
        "create_plane_work_item",
    ]);
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(manifest))
        .expect("Could not build PRISM-AI");
}
