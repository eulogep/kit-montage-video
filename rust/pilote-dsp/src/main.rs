//! Pilote P10 — portage fidèle de `video_kit.sfx.music` (même ordre des opérations flottantes, même quantification),
//! pour une comparaison mesurée Python / Python optimisé / Rust. Non intégré au kit tant que les seuils de
//! docs/RUST.md ne sont pas tenus.
//!
//! usage : vk-pilote-dsp musique <sortie.wav> <debut:duree:humeur,...> [fondu]
use std::f64::consts::PI;
use std::fs::File;
use std::io::{BufWriter, Write};

const SR: f64 = 44100.0;

struct Mood {
    chords: [[f64; 3]; 4],
    nappe: bool,
    bpm: f64,
    motif: &'static [f64],
}

fn mood(name: &str) -> Mood {
    match name {
        "tic-tac" => Mood {
            chords: [[220.0, 261.63, 329.63], [196.0, 246.94, 293.66], [174.61, 220.0, 261.63], [196.0, 246.94, 329.63]],
            nappe: false, bpm: 92.0, motif: &[0.0, 1.0, 2.0, 3.0, 3.5],
        },
        "grave" => Mood {
            chords: [[110.0, 164.81, 220.0], [98.0, 146.83, 196.0], [87.31, 130.81, 174.61], [98.0, 146.83, 196.0]],
            nappe: true, bpm: 60.0, motif: &[],
        },
        _ => Mood {
            chords: [[261.63, 329.63, 392.0], [293.66, 349.23, 440.0], [246.94, 293.66, 392.0], [261.63, 329.63, 392.0]],
            nappe: false, bpm: 104.0, motif: &[0.0, 0.5, 1.5, 2.0, 3.0],
        },
    }
}

#[inline]
fn voice_pince(f: f64, t: f64) -> f64 {
    ((2.0 * PI * f * t).sin() + 0.3 * (4.0 * PI * f * t).sin()) * (-t * 7.0).exp()
}

fn music(segs: &[(f64, f64, String)], fade: f64) -> Vec<f64> {
    let total = segs.iter().map(|s| s.0 + s.1).fold(f64::MIN, f64::max) + fade;
    let n = (total * SR) as usize;
    let mut out = vec![0.0f64; n];
    for (debut, duree, humeur) in segs {
        let m = mood(humeur);
        let beat = 60.0 / m.bpm;
        let a0 = ((debut - fade / 2.0).max(0.0) * SR) as usize;
        let a1 = (total.min(debut + duree + fade / 2.0) * SR) as usize;
        let bar = 4.0 * beat;
        let nm = m.motif.len();
        for i in a0..a1.min(n) {
            let t = i as f64 / SR;
            let env = 1.0f64.min((t - (debut - fade / 2.0)) / fade).min(((debut + duree + fade / 2.0) - t) / fade);
            if env <= 0.0 {
                continue;
            }
            let ch = &m.chords[((t / bar) as usize) % 4];
            let mut v = 0.0f64;
            if m.nappe {
                let sw = 0.5 + 0.5 * (2.0 * PI * t / (bar * 2.0)).sin();
                let mut s = 0.0f64;
                for &f in ch.iter() {
                    s += (2.0 * PI * f * t).sin() + 0.5 * (2.0 * PI * f * 1.003 * t).sin();
                }
                v = s * (0.10 + 0.05 * sw);
            } else {
                let tb = t % bar;
                for (k, &pos) in m.motif.iter().enumerate() {
                    let dt = tb - pos * beat;
                    if dt >= 0.0 && dt < 1.2 {
                        let f = ch[k % 3] * if k == nm - 1 { 2.0 } else { 1.0 };
                        v += 0.33 * voice_pince(f, dt);
                    }
                }
                v += 0.05 * (2.0 * PI * ch[0] / 2.0 * t).sin();
            }
            out[i] += v * env;
        }
    }
    out
}

fn write_wav(path: &str, x: &[f64]) -> std::io::Result<()> {
    let peak = x.iter().fold(0.0f64, |a, &v| a.max(v.abs())).max(1e-9);
    let k = if peak > 0.89 { 0.89 / peak } else { 1.0 };
    let data_len = (x.len() * 2) as u32;
    let mut w = BufWriter::new(File::create(path)?);
    w.write_all(b"RIFF")?;
    w.write_all(&(36 + data_len).to_le_bytes())?;
    w.write_all(b"WAVEfmt ")?;
    w.write_all(&16u32.to_le_bytes())?;
    w.write_all(&1u16.to_le_bytes())?;
    w.write_all(&1u16.to_le_bytes())?;
    w.write_all(&(SR as u32).to_le_bytes())?;
    w.write_all(&((SR as u32) * 2).to_le_bytes())?;
    w.write_all(&2u16.to_le_bytes())?;
    w.write_all(&16u16.to_le_bytes())?;
    w.write_all(b"data")?;
    w.write_all(&data_len.to_le_bytes())?;
    for &v in x {
        let s = ((v * k).min(1.0).max(-1.0) * 32767.0) as i16; // troncature vers zéro, comme int() en Python
        w.write_all(&s.to_le_bytes())?;
    }
    w.flush()
}

fn main() {
    let a: Vec<String> = std::env::args().collect();
    if a.len() < 4 || a[1] != "musique" {
        eprintln!("usage : vk-pilote-dsp musique <sortie.wav> <debut:duree:humeur,...> [fondu]");
        std::process::exit(2);
    }
    let segs: Vec<(f64, f64, String)> = a[3]
        .split(',')
        .map(|s| {
            let p: Vec<&str> = s.split(':').collect();
            (p[0].parse().expect("debut"), p[1].parse().expect("duree"), p[2].to_string())
        })
        .collect();
    let fade = a.get(4).map(|s| s.parse().expect("fondu")).unwrap_or(1.0);
    let x = music(&segs, fade);
    write_wav(&a[2], &x).expect("écriture wav");
}
