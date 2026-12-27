//! What the PC itself plays (WASAPI loopback of the usual speaker), 16 kHz mono, for core/other.mjs. Only while the microphone is open.
//! The pieces are told to the page (window.__hearthside), not asked for by it: an invoke() goes through a request of WebView2's, and fifty of
//! them a second cost more than all the rest of the waiting (measured: test/compare.mjs --parts).
use base64::{Engine, engine::general_purpose::STANDARD};
use serde_json::json;
use std::{collections::VecDeque, sync::{Mutex, atomic::{AtomicU32, Ordering}, mpsc}, time::Duration};
use tauri::{AppHandle, Manager, State};
use tokio::sync::oneshot;
use wasapi::{DeviceEnumerator, Direction, SampleType, StreamMode, WaveFormat};

const EVERY: u64 = 60;  // ms. core/other.mjs takes the PC's sound up to 300 ms late
static COUNT: AtomicU32 = AtomicU32::new(0);
#[derive(Default)]
pub struct Sound(Mutex<Option<mpsc::Sender<()>>>);

/// what WASAPI gave (32-bit float) as 16-bit, or nothing when all of it is silence: the page plays silence by itself
fn piece(held: &mut VecDeque<u8>) -> Option<String> {
    let bytes: Vec<u8> = held.drain(..).collect();
    let out: Vec<u8> = bytes.chunks_exact(4).flat_map(|c| ((f32::from_le_bytes([c[0], c[1], c[2], c[3]]).clamp(-1.0, 1.0) * 32767.0) as i16).to_le_bytes()).collect();
    out.iter().any(|b| *b != 0).then(|| STANDARD.encode(out))
}

fn take(app: AppHandle, id: u32, stop: mpsc::Receiver<()>, ready: oneshot::Sender<Result<(), String>>) {
    let _ = wasapi::initialize_mta().ok();
    let open = || -> Result<_, wasapi::WasapiError> {
        let devices = DeviceEnumerator::new()?;
        let device = devices.get_default_device(Direction::Render)?;
        let id = device.get_id()?;
        let mut client = device.get_iaudioclient()?;
        client.initialize_client(&WaveFormat::new(32, 32, SampleType::Float, 16000, 1, None), Direction::Capture, StreamMode::PollingShared { autoconvert: true, buffer_duration_hns: 5_000_000 }, None)?;
        let capture = client.get_audiocaptureclient()?;
        client.start_stream()?;
        Ok((devices, id, client, capture))
    };
    let (devices, id_of, client, capture) = match open() {
        Ok(x) => { let _ = ready.send(Ok(())); x }
        Err(e) => { let _ = ready.send(Err(e.to_string())); return; }
    };
    let mut held = VecDeque::new();
    let (mut turns, mut odd) = (0u32, false);
    while matches!(stop.recv_timeout(Duration::from_millis(EVERY)), Err(mpsc::RecvTimeoutError::Timeout)) {
        let got = loop {
            let before = held.len();
            match capture.get_next_packet_size() {
                Ok(Some(n)) if n > 0 => match capture.read_from_device_to_deque(&mut held) {
                    Err(e) => break Err(e.to_string()),
                    // said to be there, and nothing came, or more than a second of it at once: the next turn looks again, or this would go round and round
                    Ok(_) if held.len() == before || held.len() > 64_000 => {
                        if !odd { odd = true; app.state::<crate::Core>().log.write("pc-sound-odd", &format!("{n} frames said, {} bytes came, {} held", held.len() - before, held.len())); }
                        break Ok(());
                    }
                    Ok(_) => {}
                },
                Ok(_) => break Ok(()),
                Err(e) => break Err(e.to_string()),
            }
        };
        turns += 1;
        // another speaker is the usual one now: say so, and the window opens this again
        let moved = turns % 16 == 0 && devices.get_default_device(Direction::Render).and_then(|d| d.get_id()).is_ok_and(|now| now != id_of);
        if let Some(why) = got.err().or(moved.then(|| "another speaker".to_string())) { crate::tell(&app, json!({ "pc": { "id": id, "end": why } })); break; }
        if let Some(b) = piece(&mut held) { crate::tell(&app, json!({ "pc": { "id": id, "piece": b } })); }
    }
    let _ = client.stop_stream();
}

/// -> the number its pieces carry. The one before ends with its sender
#[tauri::command]
pub async fn pc_sound_open(app: AppHandle, sound: State<'_, Sound>) -> Result<u32, String> {
    let ((stop, stopped), (ready, is_ready), id) = (mpsc::channel(), oneshot::channel(), COUNT.fetch_add(1, Ordering::Relaxed) + 1);
    *sound.0.lock().unwrap() = Some(stop);
    std::thread::Builder::new().name("pc-sound".into()).spawn(move || take(app, id, stopped, ready)).map_err(|e| e.to_string())?;
    is_ready.await.map_err(|e| e.to_string())??;
    Ok(id)
}

#[tauri::command]
pub fn pc_sound_close(sound: State<'_, Sound>) { sound.end(); }
impl Sound { pub fn end(&self) { self.0.lock().unwrap().take(); } }
