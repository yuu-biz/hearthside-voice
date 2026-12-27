//! The token on the disk: DPAPI, so that only this Windows account reads it (what Electron's safeStorage does with a key in between).
//! from_electron() reads what the Electron app sealed: AES-256-GCM ("v10", nonce, text, tag) with the key that Local State holds under DPAPI.
use base64::{Engine, engine::general_purpose::STANDARD};
use std::{fs, path::Path};
use windows::Win32::{Foundation::{HLOCAL, LocalFree}, Security::Cryptography::*};

type Res<T> = Result<T, String>;
const MARK: &str = "dpapi:";

fn dpapi(data: &[u8], seal: bool) -> Res<Vec<u8>> {
    let from = CRYPT_INTEGER_BLOB { cbData: data.len() as u32, pbData: data.as_ptr() as *mut u8 };
    let mut to = CRYPT_INTEGER_BLOB::default();
    unsafe {
        if seal { CryptProtectData(&from, None, None, None, None, CRYPTPROTECT_UI_FORBIDDEN, &mut to) }
        else { CryptUnprotectData(&from, None, None, None, None, CRYPTPROTECT_UI_FORBIDDEN, &mut to) }
        .map_err(|e| format!("DPAPI: {}", e.message()))?;
        let out = std::slice::from_raw_parts(to.pbData, to.cbData as usize).to_vec();
        LocalFree(Some(HLOCAL(to.pbData as _)));
        Ok(out)
    }
}

pub fn seal(text: &str) -> Res<String> {
    Ok(format!("{MARK}{}", STANDARD.encode(dpapi(text.as_bytes(), true)?)))
}

pub fn unseal(saved: &str) -> Res<String> {
    let b = STANDARD.decode(saved.strip_prefix(MARK).ok_or("not sealed by this app")?).map_err(|e| e.to_string())?;
    String::from_utf8(dpapi(&b, false)?).map_err(|e| e.to_string())
}

fn gcm(key: &[u8], blob: &[u8]) -> Res<Vec<u8>> {
    if blob.len() < 12 + 16 { return Err("too short".into()); }
    let (nonce, rest) = blob.split_at(12);
    let (text, tag) = rest.split_at(rest.len() - 16);
    let mut h = BCRYPT_KEY_HANDLE::default();
    let mut out = vec![0u8; text.len()];
    let mut n = 0u32;
    unsafe {
        BCryptGenerateSymmetricKey(BCRYPT_AES_GCM_ALG_HANDLE, &mut h, None, key, 0).ok().map_err(|e| e.message())?;
        let info = BCRYPT_AUTHENTICATED_CIPHER_MODE_INFO {
            cbSize: size_of::<BCRYPT_AUTHENTICATED_CIPHER_MODE_INFO>() as u32, dwInfoVersion: 1,
            pbNonce: nonce.as_ptr() as *mut u8, cbNonce: 12, pbTag: tag.as_ptr() as *mut u8, cbTag: 16, ..Default::default()
        };
        let r = BCryptDecrypt(h, Some(text), Some(&info as *const _ as *const _), None, Some(&mut out), &mut n, BCRYPT_FLAGS(0));
        let _ = BCryptDestroyKey(h);
        r.ok().map_err(|e| e.message())?;
    }
    Ok(out)
}

/// dir: the Electron app's folder (settings.json, Local State); saved: settings.json's `secret` or `token`
pub fn from_electron(dir: &Path, saved: &str) -> Res<String> {
    let blob = STANDARD.decode(saved).map_err(|e| e.to_string())?;
    let body = blob.strip_prefix(b"v10").ok_or_else(|| format!("a form not known here ({})", String::from_utf8_lossy(&blob[..blob.len().min(3)]).escape_debug()))?;
    let state: serde_json::Value = serde_json::from_slice(&fs::read(dir.join("Local State")).map_err(|e| e.to_string())?).map_err(|e| e.to_string())?;
    let key = STANDARD.decode(state["os_crypt"]["encrypted_key"].as_str().ok_or("no key in Local State")?).map_err(|e| e.to_string())?;
    let key = dpapi(key.strip_prefix(b"DPAPI").ok_or("the key is not under DPAPI")?, false)?;
    String::from_utf8(gcm(&key, body)?).map_err(|e| e.to_string())
}
