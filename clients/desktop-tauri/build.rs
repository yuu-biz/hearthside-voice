fn main() {
    // the exe needs no Visual C++ runtime installed
    let windows = tauri_build::WindowsAttributes::new().window_icon_path("stage/icon.ico").static_vc_runtime(true);
    tauri_build::try_build(tauri_build::Attributes::new().windows_attributes(windows)).expect("tauri-build");
}
