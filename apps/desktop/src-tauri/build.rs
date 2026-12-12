fn main() {
    let manifest = tauri_build::AppManifest::new().commands(&["get_readiness"]);
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(manifest))
        .expect("Could not build PRISM-AI");
}
