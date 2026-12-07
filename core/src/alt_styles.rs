// ---------- 结构性风格绘制（vhs / hud / zine / minimal） ----------
// 这些风格不只换配色：背景纹理、标题排版、歌词版式、四角装饰都不同。
// 本文件由 main.rs 的 include! 引入（同一模块）。

fn pick_lyric<'a>(p: &'a Project, t_raw: f64) -> Option<(&'a Lyric, usize)> {
    let mut idx: i64 = -1;
    for (i, l) in p.lyrics.iter().enumerate() {
        if l.t <= t_raw + 1e-9 {
            idx = i as i64;
        }
    }
    if idx < 0 {
        return None;
    }
    if t_raw >= end_t(p) {
        return None;
    }
    let line = &p.lyrics[idx as usize];
    if p.lyrics_builtin {
        if in_blank(t_raw) {
            return None;
        }
    } else {
        let next_t = p.lyrics.get(idx as usize + 1).map(|l| l.t).unwrap_or(1.0e9);
        let hold = pv(p, "lyric_hold", 6.0).max(0.5) as f64;
        if t_raw - line.t > (next_t - line.t).min(hold) {
            return None;
        }
    }
    Some((line, idx as usize))
}

fn draw_bg_alt(pm: &mut Pixmap, lay: Lay, w: f32, h: f32, ink: Rgb, accent: Rgb, bar: i64, t_raw: f64) {
    match lay {
        Lay::Vhs => {
            scanlines(pm, w, h, ink, 3.0, 0.085);
            let lw = w * 0.012;
            rect(pm, 0.0, 0.0, lw, h, accent, 0.55);
            rect(pm, w - lw, 0.0, lw, h, accent, 0.55);
            let y = ((t_raw * 0.18) % 1.0) as f32 * h;
            rect(pm, 0.0, (y - 16.0).max(0.0), w, 32.0, VHS_PAPER, 0.055);
        }
        Lay::Hud => {
            grid(pm, w, h, ink, 0.10);
            for r in [300.0f32, 420.0, 540.0] {
                ring(pm, w * 0.5, h * 0.5, r, 1.5, accent, 0.26);
            }
            let n = 48i32;
            for i in 0..n {
                let a = i as f32 / n as f32 * std::f32::consts::TAU + bar as f32 * 0.10;
                let r0 = 556.0;
                let r1 = if i % 4 == 0 { 574.0 } else { 562.0 };
                line(
                    pm,
                    w * 0.5 + a.cos() * r0,
                    h * 0.5 + a.sin() * r0,
                    w * 0.5 + a.cos() * r1,
                    h * 0.5 + a.sin() * r1,
                    1.2,
                    accent,
                    0.5,
                );
            }
            rect(pm, w * 0.865, 0.0, 1.5, h, accent, 0.22);
            rect(pm, 0.0, h * 0.14, 1.5, h * 0.72, accent, 0.16);
        }
        Lay::Zine => {
            halftone(pm, w, h, ink);
            rect(pm, w * 0.68, h * 0.06, w * 0.28, h * 0.28, accent, 0.90);
            rect(pm, -w * 0.02, h * 0.58, w * 0.26, h * 0.26, ink, 0.12);
            rect(pm, w * 0.70, h * 0.44, w * 0.18, h * 0.12, ink, 0.10);
            let mut x = 0.0f32;
            while x < w {
                let hh = 8.0 + 14.0 * hash(x as f64 * 0.13 + bar as f64) as f32;
                rect(pm, x, h * 0.86, 15.0, hh, ink, 0.20);
                x += 17.0;
            }
        }
        Lay::Minimal => {
            line(pm, w * 0.06, h * 0.10, w * 0.06, h * 0.90, 1.0, ink, 0.30);
            line(pm, 0.0, h * 0.62, w, h * 0.62, 1.0, ink, 0.14);
            grid(pm, w, h, ink, 0.05);
        }
        Lay::Swiss => {
            grid(pm, w, h, ink, 0.07);
            rect(pm, 0.0, h * 0.17, w, h * 0.045, accent, 0.92);
            rect(pm, w * 0.5, 0.0, 1.5, h, ink, 0.30);
        }
        Lay::Editorial => {
            halftone(pm, w, h, ink);
            rect(pm, w * 0.05, h * 0.075, w * 0.90, 2.0, ink, 0.55);
            rect(pm, w * 0.05, h * 0.925, w * 0.90, 2.0, ink, 0.55);
            rect(pm, w * 0.325, h * 0.10, 1.0, h * 0.80, ink, 0.18);
            rect(pm, w * 0.675, h * 0.10, 1.0, h * 0.80, ink, 0.18);
        }
        Lay::Brutal => {
            rect(pm, 0.0, 0.0, w, h * 0.035, ink, 0.95);
            rect(pm, 0.0, h - h * 0.035, w, h * 0.035, ink, 0.95);
            rect(pm, w * 0.62, h * 0.10, w * 0.34, h * 0.30, accent, 0.92);
            rect(pm, w * 0.04, h * 0.06, w * 0.26, h * 0.22, ink, 0.10);
        }
        Lay::Bauhaus => {}
    }
}

fn draw_title_alt(
    pm: &mut Pixmap,
    fonts: &Fonts,
    p: &Project,
    lay: Lay,
    w: f32,
    h: f32,
    ink: Rgb,
    bg: Rgb,
    accent: Rgb,
) {
    let title = p
        .title
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .unwrap_or("BEATSYNC");
    let artist = p.artist.as_deref().map(str::trim).unwrap_or("");
    match lay {
        Lay::Vhs => {
            if let Some(m) = &fonts.mono {
                let up = title.to_uppercase();
                let mut s2 = 76.0f32;
                while s2 > 34.0 && m.width(s2, &up) > w * 0.78 {
                    s2 *= 0.92;
                }
                m.draw_tracked(pm, w * 0.07, h * 0.32, s2, 0.10, &up, ink, 1.0);
                line(pm, w * 0.07, h * 0.35, w * 0.07 + m.width(s2, &up) + 10.0, h * 0.35, 3.0, accent, 0.9);
                if !artist.is_empty() {
                    m.draw_tracked(pm, w * 0.07, h * 0.32 + 54.0, 26.0, 0.22, &artist.to_uppercase(), accent, 1.0);
                }
                circle(pm, w * 0.07 - 18.0, h * 0.145 - 7.0, 6.0, accent, 0.9);
                m.draw_tracked(pm, w * 0.07, h * 0.145, 22.0, 0.28, "PLAY", ink, 0.7);
            }
        }
        Lay::Hud => {
            if let Some(m) = &fonts.mono {
                let up = title.to_uppercase();
                let mut s2 = 72.0f32;
                while s2 > 30.0 && m.width(s2 * 1.22, &up) > w * 0.62 {
                    s2 *= 0.92;
                }
                let tw = m.width(s2 * 1.22, &up);
                m.draw_tracked(pm, w * 0.5 - tw / 2.0, h * 0.46, s2, 0.22, &up, ink, 1.0);
                line(pm, w * 0.5 - tw / 2.0 - 30.0, h * 0.46 - 26.0, w * 0.5 - tw / 2.0 - 30.0, h * 0.46 + 30.0, 2.0, accent, 0.85);
                line(pm, w * 0.5 + tw / 2.0 + 30.0, h * 0.46 - 26.0, w * 0.5 + tw / 2.0 + 30.0, h * 0.46 + 30.0, 2.0, accent, 0.85);
                let mut uy = h * 0.46 + 62.0;
                if !artist.is_empty() {
                    let au = artist.to_uppercase();
                    m.draw_tracked(pm, w * 0.5 - m.width(24.0 * 1.3, &au) / 2.0, uy, 24.0, 0.3, &au, accent, 0.95);
                    uy += 34.0;
                }
                m.draw_tracked(pm, w * 0.5 - m.width(17.0 * 1.3, "SYSTEM ONLINE") / 2.0, uy, 17.0, 0.3, "SYSTEM ONLINE", ink, 0.55);
            }
        }
        Lay::Zine => {
            if let Some(a) = &fonts.anton {
                let mut s2 = 168.0f32;
                while s2 > 58.0 && a.width(s2, title) > w * 0.56 {
                    s2 *= 0.92;
                }
                let tw = a.width(s2, title);
                rect(pm, w * 0.08 - 16.0, h * 0.33 - s2 * 1.02, tw + 32.0, s2 * 1.20, accent, 0.92);
                a.draw_tracked_mode(pm, w * 0.08, h * 0.33, s2, 0.0, title, ink, 1.0, false);
                if !artist.is_empty() {
                    if let Some(m) = &fonts.mono {
                        m.draw_tracked(pm, w * 0.08, h * 0.33 + 48.0, 26.0, 0.24, &artist.to_uppercase(), ink, 0.9);
                    }
                }
                rect(pm, w * 0.08 + tw * 0.55, h * 0.33 - s2 * 1.02 - 12.0, 130.0, 18.0, bg, 0.7);
            }
        }
        Lay::Minimal => {
            if let Some(a) = &fonts.anton {
                let mut s2 = 84.0f32;
                while s2 > 36.0 && a.width(s2, title) > w * 0.70 {
                    s2 *= 0.92;
                }
                line(pm, w * 0.08, h * 0.705, w * 0.08 + 240.0, h * 0.705, 1.5, ink, 0.5);
                a.draw_tracked_mode(pm, w * 0.08, h * 0.785, s2, 0.0, title, ink, 1.0, false);
                if !artist.is_empty() {
                    if let Some(m) = &fonts.mono {
                        m.draw_tracked(pm, w * 0.08, h * 0.785 + 40.0, 22.0, 0.30, &artist.to_uppercase(), accent, 0.9);
                    }
                }
            }
        }
        Lay::Swiss => {
            if let Some(a) = &fonts.anton {
                if let Some(m) = &fonts.mono {
                    m.draw_tracked(pm, w * 0.08, h * 0.235, 20.0, 0.30, "01 / TITLE", accent, 0.95);
                }
                let mut s2 = 132.0f32;
                while s2 > 48.0 && a.width(s2, title) > w * 0.72 {
                    s2 *= 0.92;
                }
                a.draw_tracked_mode(pm, w * 0.08, h * 0.35, s2, 0.0, title, ink, 1.0, false);
                line(pm, w * 0.08, h * 0.39, w * 0.08 + w * 0.42, h * 0.39, 6.0, accent, 0.95);
                if !artist.is_empty() {
                    if let Some(m) = &fonts.mono {
                        m.draw_tracked(pm, w * 0.08, h * 0.44, 24.0, 0.20, &artist.to_uppercase(), ink, 0.85);
                    }
                }
            }
        }
        Lay::Editorial => {
            if let Some(a) = &fonts.anton {
                if let Some(m) = &fonts.mono {
                    let head = format!("VOL.01 — {}", p.year.as_deref().unwrap_or("2026"));
                    m.draw_tracked(pm, w * 0.06, h * 0.112, 18.0, 0.34, &head, ink, 0.7);
                }
                let mut s2 = 150.0f32;
                while s2 > 56.0 && a.width(s2, title) > w * 0.80 {
                    s2 *= 0.92;
                }
                a.draw_tracked_mode(pm, w * 0.10, h * 0.52, s2, 0.0, title, ink, 1.0, false);
                line(pm, w * 0.10, h * 0.555, w * 0.90, h * 0.555, 2.0, accent, 0.9);
                if !artist.is_empty() {
                    if let Some(m) = &fonts.mono {
                        m.draw_tracked(pm, w * 0.10, h * 0.61, 22.0, 0.26, &artist.to_uppercase(), ink, 0.8);
                    }
                }
            }
        }
        Lay::Brutal => {
            if let Some(a) = &fonts.anton {
                let up = title.to_uppercase();
                let mut s2 = 190.0f32;
                while s2 > 60.0 && a.width(s2, &up) > w * 0.88 {
                    s2 *= 0.92;
                }
                let tw = a.width(s2, &up);
                rect(pm, w * 0.04, h * 0.50 - s2 * 0.92, tw + 44.0, s2 * 1.30, accent, 0.95);
                a.draw_tracked_mode(pm, w * 0.04 + 22.0, h * 0.50, s2, 0.0, &up, bg, 1.0, false);
                if !artist.is_empty() {
                    if let Some(m) = &fonts.mono {
                        m.draw_tracked(pm, w * 0.06, h * 0.64, 24.0, 0.18, &artist.to_uppercase(), ink, 0.9);
                    }
                }
            }
        }
        Lay::Bauhaus => {}
    }
}

fn draw_lyric_alt(
    pm: &mut Pixmap,
    p: &Project,
    fonts: &Fonts,
    lay: Lay,
    t_raw: f64,
    gf: f64,
    w: f32,
    h: f32,
    ink: Rgb,
    bg: Rgb,
    accent: Rgb,
    show_zh: bool,
) {
    let (ly, _idx) = match pick_lyric(p, t_raw) {
        Some(v) => v,
        None => return,
    };
    let cjk = ly.en.chars().any(is_cjk_char);
    let font: &Text = if cjk {
        match &fonts.bold {
            Some(f) => f,
            None => return,
        }
    } else {
        let opt = match lay {
            Lay::Vhs | Lay::Hud => fonts.mono.as_ref(),
            _ => fonts.anton.as_ref(),
        };
        match opt {
            Some(f) => f,
            None => return,
        }
    };
    let txt = ly.en.replace(' ', "\u{00A0}");
    let wrap = match lay {
        Lay::Vhs | Lay::Hud => 26,
        _ => 20,
    };
    let lines = split_words(&txt, wrap);
    if lines.is_empty() {
        return;
    }
    let base = match lay {
        Lay::Vhs => 52.0,
        Lay::Hud => 56.0,
        Lay::Zine => 104.0,
        Lay::Minimal => 60.0,
        Lay::Swiss => 76.0,
        Lay::Editorial => 66.0,
        Lay::Brutal => 92.0,
        Lay::Bauhaus => 90.0,
    };
    let mut size = base * pv(p, "lyric_scale", 1.0);
    if cjk {
        size *= 0.90;
    }
    let mut guard = 0;
    while guard < 14 {
        let mx = lines.iter().map(|l| font.width(size, l)).fold(0.0f32, f32::max);
        let limit = match lay {
            Lay::Vhs | Lay::Hud | Lay::Minimal => w * 0.86,
            _ => w * 0.80,
        };
        if mx <= limit || size <= 30.0 {
            break;
        }
        size *= 0.92;
        guard += 1;
    }
    let lh = size * 1.16;
    let age = (gf - snap_frame(p, ly.t)).max(0.0) as f32;
    let appear = (age / 6.0).clamp(0.0, 1.0);
    let rise = 20.0 * (1.0 - appear);
    let n = lines.len() as f32;
    let zh = if show_zh { ly.zh.as_str() } else { "" };
    match lay {
        Lay::Vhs => {
            // 字幕带别压到底部四角小字（标签基线在 h-40）：带到 0.91h 为止
            let band_y = h * 0.735;
            let band_h = h * 0.175;
            rect(pm, 0.0, band_y, w, band_h, ink, 0.92);
            let mut y = band_y + band_h * 0.58 - (n - 1.0) * lh * 0.5 + rise;
            for l in &lines {
                font.draw_tracked_mode(pm, w * 0.07, y, size, 0.04, l, bg, appear, false);
                y += lh;
            }
            if !zh.is_empty() {
                if let Some(b) = &fonts.bold {
                    b.draw_tracked(pm, w * 0.07, band_y - 18.0, size * 0.5, 0.02, zh, accent, appear);
                }
            }
        }
        Lay::Hud => {
            let mut y = h * 0.60 - (n - 1.0) * lh * 0.5 + rise;
            let mut mx = 0.0f32;
            for l in &lines {
                let tw = font.width(size, l);
                mx = mx.max(tw);
                font.draw_tracked_mode(pm, w * 0.5 - tw / 2.0, y, size, 0.10, l, ink, appear, false);
                y += lh;
            }
            let uy = h * 0.60 + (n - 1.0) * lh * 0.5 + rise + 28.0;
            line(pm, w * 0.5 - mx / 2.0, uy, w * 0.5 + mx / 2.0, uy, 2.0, accent, 0.85);
            if !zh.is_empty() {
                if let Some(b) = &fonts.bold {
                    b.draw_tracked(
                        pm,
                        w * 0.5 - b.width(size * 0.46, zh) / 2.0,
                        uy + 40.0,
                        size * 0.46,
                        0.02,
                        zh,
                        accent,
                        appear,
                    );
                }
            }
        }
        Lay::Zine => {
            let mut mx = 0.0f32;
            for l in &lines {
                mx = mx.max(font.width(size, l));
            }
            let py = h * 0.50 - (n - 1.0) * lh * 0.5 + rise;
            rect(pm, w * 0.08 - 18.0, py - size * 0.86, mx + 36.0, n * lh + size * 0.3, bg, 0.97);
            rect(pm, w * 0.10 - 8.0, py - size * 0.86 - 14.0, 110.0, 16.0, accent, 0.9);
            let mut y = py + size * 0.35;
            for l in &lines {
                font.draw_tracked_mode(pm, w * 0.10, y, size, 0.0, l, ink, appear, false);
                y += lh;
            }
            if !zh.is_empty() {
                if let Some(b) = &fonts.bold {
                    b.draw_tracked(pm, w * 0.10, py + n * lh + size * 0.5, size * 0.34, 0.02, zh, ink, appear * 0.9);
                }
            }
        }
        Lay::Minimal => {
            let mut y = h * 0.66 + rise;
            let mut mx = 0.0f32;
            for l in &lines {
                mx = mx.max(font.width(size, l));
            }
            line(pm, w * 0.08, y - size * 0.95, w * 0.08 + mx, y - size * 0.95, 1.0, accent, 0.7);
            for l in &lines {
                font.draw_tracked_mode(pm, w * 0.08, y, size, 0.0, l, ink, appear, false);
                y += lh;
            }
            if !zh.is_empty() {
                if let Some(b) = &fonts.bold {
                    b.draw_tracked(pm, w * 0.08, y + size * 0.2, size * 0.42, 0.02, zh, accent, appear * 0.9);
                }
            }
        }
        Lay::Swiss => {
            let mut mx = 0.0f32;
            for l in &lines {
                mx = mx.max(font.width(size, l));
            }
            let y0 = h * 0.60 + rise;
            line(pm, w * 0.08, y0 - size * 0.95, w * 0.08 + mx, y0 - size * 0.95, 5.0, accent, 0.95);
            let mut y = y0;
            for l in &lines {
                font.draw_tracked_mode(pm, w * 0.08, y, size, 0.0, l, ink, appear, false);
                y += lh;
            }
            if !zh.is_empty() {
                if let Some(b) = &fonts.bold {
                    let tw = b.width(size * 0.40, zh);
                    rect(pm, w * 0.08 - 6.0, y - size * 0.34, tw + 12.0, size * 0.58, bg, 0.92);
                    b.draw_tracked(pm, w * 0.08, y + size * 0.18, size * 0.40, 0.02, zh, accent, appear * 0.95);
                }
            }
        }
        Lay::Editorial => {
            let mut mx = 0.0f32;
            for l in &lines {
                mx = mx.max(font.width(size, l));
            }
            let mut y = h * 0.60 - (n - 1.0) * lh * 0.5 + rise;
            for l in &lines {
                let tw = font.width(size, l);
                font.draw_tracked_mode(pm, w * 0.5 - tw / 2.0, y, size, 0.0, l, ink, appear, false);
                y += lh;
            }
            line(pm, w * 0.5 - mx / 2.0, y - lh * 0.35, w * 0.5 + mx / 2.0, y - lh * 0.35, 1.5, ink, 0.55);
            if !zh.is_empty() {
                if let Some(b) = &fonts.bold {
                    b.draw_tracked(pm, w * 0.5 - b.width(size * 0.44, zh) / 2.0, y + size * 0.20, size * 0.44, 0.03, zh, ink, appear * 0.9);
                }
            }
        }
        Lay::Brutal => {
            let mut mx = 0.0f32;
            for l in &lines {
                mx = mx.max(font.width(size, l));
            }
            let bw = (mx + size * 0.9).min(w * 0.90);
            let by = h * 0.58 - (n - 1.0) * lh * 0.5 + rise;
            rect(pm, w * 0.05, by - size * 0.92, bw, n * lh + size * 0.4, ink, 0.94);
            rect(pm, w * 0.05, by - size * 0.92, 12.0, n * lh + size * 0.4, accent, 1.0);
            let mut y = by;
            for l in &lines {
                font.draw_tracked_mode(pm, w * 0.05 + 26.0, y, size, 0.0, l, bg, appear, false);
                y += lh;
            }
            if !zh.is_empty() {
                if let Some(b) = &fonts.bold {
                    let zy = by + n * lh - size * 0.60;
                    b.draw_tracked(pm, w * 0.05 + 26.0, zy, size * 0.34, 0.02, zh, accent, appear * 0.95);
                }
            }
        }
        Lay::Bauhaus => {}
    }
}

fn draw_decor_alt(
    pm: &mut Pixmap,
    fonts: &Fonts,
    p: &Project,
    lay: Lay,
    w: f32,
    h: f32,
    accent: Rgb,
    bar: i64,
    t_raw: f64,
    beat: f64,
) {
    let fps = p.fps.max(1.0) as f64;
    match lay {
        Lay::Vhs => {
            if let Some(m) = &fonts.mono {
                let tt = t_raw.max(0.0);
                let mm = (tt / 60.0) as i64;
                let ss = (tt - mm as f64 * 60.0) as i64;
                let ff = ((tt.fract() * fps) as i64) % (fps as i64).max(1);
                let tc = format!("{:02}:{:02}:{:02}", mm, ss, ff);
                // 时间码放右上（歌名下方），避开底部四角小字与字幕带
                let tw = m.width(24.0, &tc);
                m.draw_tracked(pm, w - w * 0.07 - tw, 104.0, 24.0, 0.10, &tc, accent, 0.95);
                // REC 放左上角标题下方，避开右上角的歌名/歌手
                let blink = if (beat.floor() as i64) % 2 == 0 { 1.0 } else { 0.35 };
                circle(pm, w * 0.07 + 6.0, 92.0, 6.0, accent, blink);
                m.draw_tracked(pm, w * 0.07 + 20.0, 99.0, 18.0, 0.28, "REC", accent, blink);
            }
        }
        Lay::Hud => {
            if let Some(m) = &fonts.mono {
                let s = format!("BPM {:.1}   BAR {:02}   {:03}", p.bpm, bar + 1, (t_raw * fps) as i64 % 1000);
                m.draw_tracked(pm, w * 0.065, 52.0, 17.0, 0.18, &s, accent, 0.85);
                let mut y = h * 0.20;
                while y < h * 0.80 {
                    line(pm, w * 0.905, y, w * 0.905 + 10.0, y, 1.0, accent, 0.30);
                    line(pm, w * 0.905, y + 7.0, w * 0.905 + 10.0, y + 7.0, 1.0, accent, 0.30);
                    y += 24.0;
                }
                m.draw_tracked(pm, w * 0.885, h * 0.86, 15.0, 0.22, "SYS", accent, 0.6);
            }
        }
        Lay::Zine => {
            if let Some(m) = &fonts.mono {
                m.draw_tracked(pm, w * 0.72, h * 0.90, 18.0, 0.3, "ZINE / 001", accent, 0.6);
            }
        }
        Lay::Minimal => {
            if let Some(m) = &fonts.mono {
                let s = format!("{:02}", bar + 1);
                let tw = m.width(20.0, &s);
                m.draw_tracked(pm, w - w * 0.08 - tw, h - 44.0, 20.0, 0.2, &s, accent, 0.55);
            }
        }
        Lay::Swiss => {
            if let Some(m) = &fonts.mono {
                let s = format!("{:02}", bar + 1);
                m.draw_tracked(pm, w * 0.08, h - 52.0, 22.0, 0.24, &s, accent, 0.75);
            }
        }
        Lay::Editorial => {
            if let Some(m) = &fonts.mono {
                let s = format!("P.{:02}", bar + 1);
                m.draw_tracked(pm, w - w * 0.10 - m.width(18.0 * 1.3, &s), h * 0.11, 18.0, 0.30, &s, accent, 0.6);
            }
        }
        Lay::Brutal => {
            if let Some(m) = &fonts.mono {
                let s = format!("#{:02}", bar + 1);
                m.draw_tracked(pm, w * 0.06, h * 0.94, 18.0, 0.28, &s, accent, 0.8);
            }
        }
        Lay::Bauhaus => {}
    }
}

fn draw_labels_alt(pm: &mut Pixmap, fonts: &Fonts, w: f32, h: f32, ink: Rgb, p: &Project, lay: Lay) {
    if fonts.label_chain().is_empty() {
        return;
    }
    let (size, inset, tr) = match lay {
        Lay::Vhs => (22.0, 92.0, 0.22),
        Lay::Hud => (19.0, 92.0, 0.26),
        Lay::Zine => (25.0, 96.0, 0.08),
        Lay::Minimal => (16.0, 96.0, 0.30),
        Lay::Swiss => (20.0, 96.0, 0.18),
        Lay::Editorial => (18.0, 90.0, 0.22),
        Lay::Brutal => (22.0, 88.0, 0.14),
        Lay::Bauhaus => (28.0, 104.0, 0.05),
    };
    let total = p.frames as f64 / p.fps.max(1e-6);
    let mm = (total / 60.0) as i64;
    let ss = (total - mm as f64 * 60.0) as i64;
    let raw_title = p.title.clone().unwrap_or_else(|| "BEATSYNC".to_string());
    let raw_artist = p.artist.clone().unwrap_or_default();
    let upper = matches!(lay, Lay::Vhs | Lay::Hud | Lay::Brutal);
    let title = if upper { raw_title.to_uppercase() } else { raw_title };
    let artist = if upper { raw_artist.to_uppercase() } else { raw_artist };
    let texts: [(String, usize); 4] = [
        (title, 0),
        (artist, 1),
        (format!("{:.0} BPM · 4/4 · {:.0}FPS", p.bpm, p.fps), 2),
        (format!("{:02}:{:02}", mm, ss), 3),
    ];
    for (s, i) in &texts {
        if s.is_empty() {
            continue;
        }
        let tw = fonts.label_width(size * (1.0 + tr), s);
        let (x, y) = match i {
            0 => (inset, 56.0),
            1 => (w - inset, 56.0),
            2 => (inset, h - 36.0),
            _ => (w - inset, h - 36.0),
        };
        let x = if matches!(i, 1 | 3) { x - tw } else { x };
        fonts.draw_label(pm, x, y, size, tr, s, ink, 1.0);
    }
}

fn draw_corners_alt(pm: &mut Pixmap, w: f32, h: f32, ink: Rgb, lay: Lay) {
    match lay {
        Lay::Hud => {
            let l = 74.0f32;
            let t = 2.0f32;
            for (x, y, dx, dy) in [
                (0.0f32, 0.0f32, 1.0f32, 1.0f32),
                (w, 0.0, -1.0, 1.0),
                (0.0, h, 1.0, -1.0),
                (w, h, -1.0, -1.0),
            ] {
                line(pm, x, y, x + dx * l, y, t, ink, 0.9);
                line(pm, x, y, x, y + dy * l, t, ink, 0.9);
            }
        }
        Lay::Vhs => {
            rect(pm, 0.0, 0.0, 96.0, 5.0, ink, 0.7);
            rect(pm, w - 96.0, h - 5.0, 96.0, 5.0, ink, 0.7);
        }
        Lay::Brutal => {
            let l = 120.0f32;
            let t = 12.0f32;
            rect(pm, 0.0, 0.0, l, t, ink, 0.95);
            rect(pm, 0.0, 0.0, t, l, ink, 0.95);
            rect(pm, w - l, h - t, l, t, ink, 0.95);
            rect(pm, w - t, h - l, t, l, ink, 0.95);
        }
        Lay::Zine | Lay::Minimal | Lay::Swiss | Lay::Editorial | Lay::Bauhaus => {}
    }
}
