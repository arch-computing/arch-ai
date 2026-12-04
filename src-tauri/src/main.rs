// Prevents additional console window on Windows in release.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    // On Ubuntu 24.04+, AppArmor restricts unprivileged bwrap user namespaces
    // for WebKitGTK. Disable bwrap for local 127.0.0.1 shell unless overridden.
    #[cfg(target_os = "linux")]
    if std::env::var_os("WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS").is_none() {
        std::env::set_var("WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS", "1");
    }

    arch_agent_desktop_lib::run();
}
