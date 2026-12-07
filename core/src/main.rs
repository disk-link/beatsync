//! beatsync-core：把 project.json 渲染成 mp4。
//!
//! 2026-12-05 重写：画面规格对齐参考成片——
//! 5 套色板按小节轮换、6 种背景变体、Anton 歌词 + HarmonyOS 中文条 + IBM Plex Mono 四角字、
//! 96 根环形频谱、四角 L 标（带脉冲）、常驻构成、每拍抛掷。
//!
//! 用法：
//!   beatsync-core render --project p.json [--start A --end B]
//!   beatsync-core render --project p.json --frame N --png out.png

use ab_glyph::{Font, FontVec, PxScale, ScaleFont};
use serde::Deserialize;
use std::collections::HashMap;
use std::fs;
use std::io::Write;
use std::sync::OnceLock;
use std::process::{Command, Stdio};
use tiny_skia::{BlendMode, Color, FilterQuality, FillRule, IntSize, LineCap, Paint, PathBuilder, Pattern, Pixmap, PixmapPaint, SpreadMode, Stroke, Transform};

type Rgb = (u8, u8, u8);

const PAPER: Rgb = (0xF1, 0xE9, 0xDA);
const INK: Rgb = (0x11, 0x11, 0x11);
const RED: Rgb = (0xE0, 0x3C, 0x31);
const YEL: Rgb = (0xF2, 0xB7, 0x05);
const BLU: Rgb = (0x1E, 0x4F, 0xA3);

/// 顺序必须和参考工程一致（bar % 5）
const SCHEMES: [(Rgb, Rgb, Rgb); 5] = [
    (PAPER, INK, RED),
    (INK, PAPER, YEL),
    (RED, PAPER, INK),
    (YEL, INK, BLU),
    (BLU, PAPER, RED),
];

// ---------- 风格主题（2026-12-06）：换调色板 + 背景变体重映射，不动绘制逻辑 ----------
const NEON_DARK: Rgb = (0x10, 0x08, 0x22);
const NEON_NIGHT: Rgb = (0x06, 0x06, 0x10);
const NEON_PAPER: Rgb = (0xE9, 0xFB, 0xFF);
const NEON_CYAN: Rgb = (0x1F, 0xE0, 0xFF);
const NEON_MAGENTA: Rgb = (0xFF, 0x2E, 0x88);

const ACID_BLACK: Rgb = (0x08, 0x08, 0x08);
const ACID_LIME: Rgb = (0xC9, 0xF5, 0x00);
const ACID_PAPER: Rgb = (0xF4, 0xF4, 0xEC);
const ACID_ORANGE: Rgb = (0xFF, 0x5E, 0x00);

const MONO_PAPER: Rgb = (0xF2, 0xF2, 0xEE);
const MONO_BLACK: Rgb = (0x0E, 0x0E, 0x0E);
const MONO_GREY: Rgb = (0x8C, 0x8C, 0x88);
const MONO_LIGHT: Rgb = (0xD9, 0xD9, 0xD3);

const SUNSET_DUSK: Rgb = (0x2B, 0x1B, 0x3D);
const SUNSET_CREAM: Rgb = (0xFF, 0xE8, 0xD6);
const SUNSET_CORAL: Rgb = (0xFF, 0x6B, 0x4A);
const SUNSET_GOLD: Rgb = (0xFF, 0xC1, 0x45);
const FOREST_NIGHT: Rgb = (0x0E, 0x1A, 0x14);
const FOREST_MOSS: Rgb = (0xC7, 0xD8, 0xB4);
const FOREST_FERN: Rgb = (0x3E, 0x7C, 0x4F);
const FOREST_BARK: Rgb = (0x8A, 0x5A, 0x2B);
const ICE_DEEP: Rgb = (0x06, 0x18, 0x26);
const ICE_WHITE: Rgb = (0xEA, 0xF6, 0xFF);
const ICE_CYAN: Rgb = (0x6F, 0xD3, 0xFF);
const ICE_BLUE: Rgb = (0x1C, 0x6F, 0xD8);
const CANDY_NAVY: Rgb = (0x1A, 0x10, 0x33);
const CANDY_PINK: Rgb = (0xFF, 0x7A, 0xB6);
const CANDY_MINT: Rgb = (0x7F, 0xF0, 0xD0);
const CANDY_YELLOW: Rgb = (0xFF, 0xE0, 0x66);
const TAPE_PAPER: Rgb = (0xEF, 0xDF, 0xBA);
const TAPE_BROWN: Rgb = (0x5E, 0x3F, 0x28);
const TAPE_ORANGE: Rgb = (0xD2, 0x5A, 0x26);
const TAPE_GREEN: Rgb = (0x2C, 0x47, 0x38);
const TAPE_CREAM: Rgb = (0xF8, 0xF0, 0xDC);

// 结构性风格（2026-12-06）：不只换配色，版式/排版/装饰都不一样
const VHS_BLACK: Rgb = (0x0B, 0x0B, 0x0D);
const VHS_PAPER: Rgb = (0xE7, 0xE2, 0xD6);
const VHS_RED: Rgb = (0xFF, 0x3B, 0x30);
const VHS_CYAN: Rgb = (0x2A, 0xD5, 0xD0);
const VHS_YEL: Rgb = (0xF5, 0xD3, 0x00);
const VHS_DARK_ALT: Rgb = (0x14, 0x12, 0x10);

const HUD_NAVY: Rgb = (0x07, 0x0E, 0x18);
const HUD_DEEP: Rgb = (0x03, 0x08, 0x10);
const HUD_CYAN: Rgb = (0x36, 0xF0, 0xFF);
const HUD_WHITE: Rgb = (0xE8, 0xF6, 0xFF);
const HUD_AMBER: Rgb = (0xFF, 0xB0, 0x30);

const ZINE_PAPER: Rgb = (0xF3, 0xEC, 0xDC);
const ZINE_INK: Rgb = (0x14, 0x12, 0x10);
const ZINE_RED: Rgb = (0xD8, 0x2C, 0x20);
const ZINE_BLUE: Rgb = (0x27, 0x4B, 0x8A);
const ZINE_YEL: Rgb = (0xE8, 0xB9, 0x3A);

const MIN_PAPER: Rgb = (0xF7, 0xF5, 0xEF);
const MIN_INK: Rgb = (0x14, 0x14, 0x14);
const MIN_GREY: Rgb = (0x9A, 0x96, 0x8C);
const MIN_SOFT: Rgb = (0x2B, 0x2B, 0x2B);

#[derive(Clone, Copy, PartialEq)]
enum Lay {
    Bauhaus,
    Vhs,
    Hud,
    Zine,
    Minimal,
    Swiss,
    Editorial,
    Brutal,
}

fn lay_of(style: &str) -> Lay {
    match style {
        "vhs" => Lay::Vhs,
        "hud" => Lay::Hud,
        "zine" => Lay::Zine,
        "minimal" => Lay::Minimal,
        "swiss" => Lay::Swiss,
        "editorial" => Lay::Editorial,
        "brutal" => Lay::Brutal,
        _ => Lay::Bauhaus,
    }
}

fn hex_rgb(s: &str) -> Option<Rgb> {
    let t = s.trim().trim_start_matches('#');
    if t.len() != 6 {
        return None;
    }
    let r = u8::from_str_radix(&t[0..2], 16).ok()?;
    let g = u8::from_str_radix(&t[2..4], 16).ok()?;
    let b = u8::from_str_radix(&t[4..6], 16).ok()?;
    Some((r, g, b))
}

/// 自定义配色：[纸色, 墨色, 强调色, 次强调色] -> 5 组轮换
fn custom_palette(cols: &[String]) -> [(Rgb, Rgb, Rgb); 5] {
    let defaults = ["#F1E9DA", "#111111", "#E03C31", "#F2B705"];
    let mut c = [PAPER, INK, RED, YEL];
    for i in 0..4 {
        let raw = cols.get(i).map(String::as_str).unwrap_or(defaults[i]);
        if let Some(rgb) = hex_rgb(raw) {
            c[i] = rgb;
        }
    }
    let [paper, ink, accent, accent2] = c;
    [
        (paper, ink, accent),
        (ink, paper, accent),
        (accent, paper, ink),
        (accent2, ink, paper),
        (paper, ink, accent2),
    ]
}

fn palette_schemes(pal: &str, custom: &[String]) -> [(Rgb, Rgb, Rgb); 5] {
    match pal {
        "neon" => [
            (NEON_DARK, NEON_PAPER, NEON_CYAN),
            (NEON_NIGHT, NEON_CYAN, NEON_MAGENTA),
            (NEON_DARK, NEON_MAGENTA, NEON_CYAN),
            (NEON_PAPER, NEON_DARK, NEON_CYAN),
            (NEON_NIGHT, NEON_PAPER, NEON_MAGENTA),
        ],
        "acid" => [
            (ACID_BLACK, ACID_PAPER, ACID_LIME),
            (ACID_LIME, ACID_BLACK, ACID_ORANGE),
            (ACID_PAPER, ACID_BLACK, ACID_ORANGE),
            (ACID_ORANGE, ACID_BLACK, ACID_LIME),
            (ACID_BLACK, ACID_LIME, ACID_ORANGE),
        ],
        "mono" => [
            (MONO_PAPER, MONO_BLACK, MONO_GREY),
            (MONO_BLACK, MONO_PAPER, MONO_GREY),
            (MONO_LIGHT, MONO_BLACK, MONO_GREY),
            (MONO_PAPER, MONO_BLACK, MONO_BLACK),
            (MONO_BLACK, MONO_PAPER, MONO_PAPER),
        ],
        "vhs" => [
            (VHS_BLACK, VHS_PAPER, VHS_RED),
            (VHS_BLACK, VHS_CYAN, VHS_PAPER),
            (VHS_PAPER, VHS_BLACK, VHS_RED),
            (VHS_BLACK, VHS_RED, VHS_CYAN),
            (VHS_DARK_ALT, VHS_PAPER, VHS_YEL),
        ],
        "hud" => [
            (HUD_NAVY, HUD_CYAN, HUD_WHITE),
            (HUD_DEEP, HUD_WHITE, HUD_CYAN),
            (HUD_NAVY, HUD_AMBER, HUD_CYAN),
            (HUD_DEEP, HUD_CYAN, HUD_AMBER),
            (HUD_NAVY, HUD_WHITE, HUD_AMBER),
        ],
        "zine" => [
            (ZINE_PAPER, ZINE_INK, ZINE_RED),
            (ZINE_RED, ZINE_PAPER, ZINE_INK),
            (ZINE_INK, ZINE_PAPER, ZINE_YEL),
            (ZINE_YEL, ZINE_INK, ZINE_RED),
            (ZINE_PAPER, ZINE_INK, ZINE_BLUE),
        ],
        "minimal" => [
            (MIN_PAPER, MIN_INK, MIN_GREY),
            (MIN_INK, MIN_PAPER, MIN_GREY),
            (MIN_PAPER, MIN_INK, MIN_SOFT),
            (MIN_PAPER, MIN_INK, MIN_INK),
            (MIN_INK, MIN_PAPER, MIN_PAPER),
        ],
        "tape" => [
            (TAPE_PAPER, TAPE_BROWN, TAPE_ORANGE),
            (TAPE_BROWN, TAPE_CREAM, TAPE_ORANGE),
            (TAPE_ORANGE, TAPE_CREAM, TAPE_BROWN),
            (TAPE_GREEN, TAPE_CREAM, TAPE_ORANGE),
            (TAPE_PAPER, TAPE_GREEN, TAPE_BROWN),
        ],
        "sunset" => [
            (SUNSET_DUSK, SUNSET_CREAM, SUNSET_CORAL),
            (SUNSET_CREAM, SUNSET_DUSK, SUNSET_GOLD),
            (SUNSET_CORAL, SUNSET_CREAM, SUNSET_DUSK),
            (SUNSET_GOLD, SUNSET_DUSK, SUNSET_CREAM),
            (SUNSET_CREAM, SUNSET_CORAL, SUNSET_DUSK),
        ],
        "forest" => [
            (FOREST_NIGHT, FOREST_MOSS, FOREST_FERN),
            (FOREST_MOSS, FOREST_NIGHT, FOREST_BARK),
            (FOREST_FERN, FOREST_MOSS, FOREST_NIGHT),
            (FOREST_BARK, FOREST_NIGHT, FOREST_MOSS),
            (FOREST_MOSS, FOREST_FERN, FOREST_NIGHT),
        ],
        "ice" => [
            (ICE_DEEP, ICE_WHITE, ICE_CYAN),
            (ICE_WHITE, ICE_DEEP, ICE_BLUE),
            (ICE_CYAN, ICE_WHITE, ICE_DEEP),
            (ICE_BLUE, ICE_DEEP, ICE_WHITE),
            (ICE_WHITE, ICE_CYAN, ICE_DEEP),
        ],
        "candy" => [
            (CANDY_NAVY, CANDY_PINK, CANDY_MINT),
            (CANDY_PINK, CANDY_NAVY, CANDY_YELLOW),
            (CANDY_MINT, CANDY_NAVY, CANDY_PINK),
            (CANDY_YELLOW, CANDY_NAVY, CANDY_MINT),
            (CANDY_NAVY, CANDY_MINT, CANDY_PINK),
        ],
        "custom" => custom_palette(custom),
        _ => SCHEMES,
    }
}

/// 解析配色：palette 优先；为空则跟随布局风格（旧工程 style=neon/acid/... 也兼容）
fn palette_of(style: &str, pal: Option<&str>) -> &'static str {
    match pal.unwrap_or("") {
        "classic" => "classic",
        "neon" => "neon",
        "acid" => "acid",
        "mono" => "mono",
        "tape" => "tape",
        "sunset" => "sunset",
        "forest" => "forest",
        "ice" => "ice",
        "candy" => "candy",
        "custom" => "custom",
        "vhs" => "vhs",
        "hud" => "hud",
        "zine" => "zine",
        "minimal" => "minimal",
        _ => match style {
            "vhs" => "vhs",
            "hud" => "hud",
            "zine" => "zine",
            "minimal" => "minimal",
            "neon" => "neon",
            "acid" => "acid",
            "mono" => "mono",
            "tape" => "tape",
            _ => "classic",
        },
    }
}

/// 背景变体重映射：不同配色有各自顺眼的 6 种底
fn bg_variant(pal: &str, bi: usize) -> usize {
    let order: [usize; 10] = match pal {
        "neon" => [3, 2, 5, 4, 0, 1, 7, 8, 9, 6],
        "acid" => [1, 4, 0, 2, 3, 5, 8, 6, 9, 7],
        "mono" => [0, 5, 2, 0, 3, 5, 7, 9, 6, 8],
        "tape" => [4, 1, 5, 0, 2, 3, 6, 9, 7, 8],
        "vhs" => [0, 1, 2, 3, 4, 5, 8, 7, 9, 6],
        "hud" => [5, 0, 1, 2, 3, 4, 9, 6, 8, 7],
        "zine" => [2, 3, 0, 4, 1, 5, 7, 9, 6, 8],
        "minimal" => [0, 1, 2, 3, 4, 5, 6, 8, 9, 7],
        "sunset" => [4, 2, 1, 3, 0, 5, 8, 7, 6, 9],
        "forest" => [3, 0, 2, 1, 4, 5, 9, 6, 8, 7],
        "ice" => [2, 4, 0, 3, 1, 5, 7, 8, 6, 9],
        "candy" => [1, 3, 2, 4, 0, 5, 8, 9, 7, 6],
        _ => [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    };
    order[bi.rem_euclid(10)]
}

// 片尾压黑的起点由工程时长决定（以前写死 119.4s，换歌后长歌从 2 分钟起就全黑）
fn end_t(p: &Project) -> f64 {
    let total = p.frames as f64 / p.fps.max(1e-6);
    (total - 3.4).max(0.0)
}
fn is_cjk_char(c: char) -> bool {
    let u = c as u32;
    (0x2E80..=0x9FFF).contains(&u)      // 汉字/部首
        || (0x3040..=0x30FF).contains(&u) // 假名
        || (0x31F0..=0x31FF).contains(&u) // 片假名扩展
        || (0xAC00..=0xD7AF).contains(&u) // 韩文
        || (0xF900..=0xFAFF).contains(&u) // 兼容汉字
        || (0xFF00..=0xFFEF).contains(&u) // 全角标点
}

const TOSS_BEATS: i32 = 2;

#[derive(Deserialize, Clone)]
struct Lyric {
    t: f64,
    en: String,
    #[serde(default)]
    zh: String,
}

#[derive(Deserialize, Clone, Default)]
struct FontsCfg {
    lyrics: Option<String>,
    bold: Option<String>,
    mono: Option<String>,
}

#[derive(Deserialize, Clone, Copy)]
struct Layers {
    #[serde(default = "tl")]
    corners: bool,
    #[serde(default = "tl")]
    crosses: bool,
    #[serde(default = "tl")]
    labels: bool,
    #[serde(default = "tl")]
    spectrum: bool,
    #[serde(default = "tl")]
    bg: bool,
    #[serde(default = "tl")]
    shapes: bool,
    #[serde(default = "tl")]
    toss: bool,
    #[serde(default = "tl")]
    rays: bool,
    #[serde(default = "tl")]
    grain: bool,
    #[serde(default = "tl")]
    lyrics: bool,
    #[serde(default = "tl")]
    zh: bool,
    #[serde(default = "tl")]
    endfade: bool,
    #[serde(default = "tl")]
    intro: bool,
    #[serde(default = "tl")]
    hatch: bool,
    #[serde(default = "tl")]
    vignette: bool,
    #[serde(default = "tl")]
    scanlines: bool,
    #[serde(default = "ff")]
    halftone_wash: bool,
    #[serde(default = "tl")]
    impact: bool,
    #[serde(default = "tl")]
    beatflash: bool,
    #[serde(default = "tl")]
    sweep: bool,
    #[serde(default = "ff")]
    letterbox: bool,
    #[serde(default = "ff")]
    ghost: bool,
    #[serde(default = "ff")]
    particles: bool,
    #[serde(default = "ff")]
    waveform: bool,
    #[serde(default = "ff")]
    dust: bool,
    #[serde(default = "ff")]
    shake: bool,
    #[serde(default = "ff")]
    rgb_split: bool,
    #[serde(default = "ff")]
    glitch: bool,
    #[serde(default = "ff")]
    zoom_punch: bool,
    #[serde(default = "ff")]
    bokeh: bool,
    #[serde(default = "ff")]
    tracking: bool,
    #[serde(default = "ff")]
    rain: bool,
    #[serde(default = "tl")]
    cover: bool,
}

fn ff() -> bool {
    false
}

fn tl() -> bool {
    true
}

impl Default for Layers {
    fn default() -> Self {
        Layers {
            corners: true,
            crosses: true,
            labels: true,
            spectrum: true,
            bg: true,
            shapes: true,
            toss: true,
            rays: true,
            grain: true,
            lyrics: true,
            zh: true,
            endfade: true,
            intro: true,
            hatch: true,
            vignette: true,
            scanlines: false,
            halftone_wash: false,
            impact: true,
            beatflash: true,
            sweep: true,
            letterbox: false,
            ghost: false,
            particles: false,
            waveform: false,
            dust: false,
            shake: false,
            rgb_split: false,
            glitch: false,
            zoom_punch: false,
            bokeh: false,
            tracking: false,
            rain: false,
            cover: true,
        }
    }
}

#[derive(Deserialize, Clone)]
struct Section {
    start: f64,
    #[serde(default)]
    style: Option<String>,
    #[serde(default)]
    palette: Option<String>,
    /// 该段自己的图层开关；None/缺省 = 跟随全局
    #[serde(default)]
    layers: Option<Layers>,
}

/// Python 侧预乘好的原始 RGBA 封面（用于片头背景）。
#[derive(Deserialize, Clone)]
struct Cover {
    path: String,
    w: u32,
    h: u32,
}

#[derive(Deserialize, Clone)]
struct Project {
    width: u32,
    height: u32,
    fps: f64,
    frames: u32,
    audio: String,
    bpm: f64,
    phase: f64,
    out: String,
    #[serde(default)]
    font: Option<String>,
    #[serde(default)]
    fonts: Option<FontsCfg>,
    #[serde(default)]
    lyrics: Vec<Lyric>,
    env: Vec<u8>,
    #[serde(default)]
    onsets: Vec<[f64; 2]>,
    #[serde(default)]
    spec: Vec<u8>,
    #[serde(default = "default_bands")]
    bands: u32,
    #[serde(default)]
    layers: Layers,
    /// 逐图层的数值参数（缺省走内置默认值，老工程文件无需该字段）
    #[serde(default)]
    params: HashMap<String, f32>,
    /// 是否使用内置词表（内置词表沿用 15–30s / 45–75s 留白规则）
    #[serde(default)]
    lyrics_builtin: bool,
    #[serde(default)]
    title: Option<String>,
    #[serde(default)]
    artist: Option<String>,
    /// 专辑名（网易云同步后可填到四角）
    #[serde(default)]
    album: Option<String>,
    /// 年份（网易云同步后可填到四角）
    #[serde(default)]
    year: Option<String>,
    /// 自定义配色：纸/墨/强调/次强调（#RRGGBB），palette=custom 时生效
    #[serde(default)]
    palette_colors: Option<Vec<String>>,
    /// 自定义配色的多阶渐变（空 = 纯色）；角度 0=左→右，90=上→下
    #[serde(default)]
    gradient_stops: Vec<String>,
    #[serde(default)]
    gradient_angle: f32,
    /// 版式风格（bauhaus / vhs / hud / zine / minimal），缺省=包豪斯
    #[serde(default)]
    style: Option<String>,
    /// 配色（classic / neon / acid / mono / tape），缺省=跟随风格
    #[serde(default)]
    palette: Option<String>,
    /// 片头封面（Python 侧转换好的 RGBA 文件）
    #[serde(default)]
    cover: Option<Cover>,
    /// 分段分镜：从 start 秒起切换版式/配色（空=整片统一）
    #[serde(default)]
    sections: Vec<Section>,
}

fn default_bands() -> u32 {
    48
}

/// 渲染缩放：预览时按 0.5 直接渲染半分辨率，省掉 3/4 的像素填充。
static RSCALE: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(1000);

fn rs() -> f32 {
    RSCALE.load(std::sync::atomic::Ordering::Relaxed) as f32 / 1000.0
}

fn mix(a: Rgb, b: Rgb, t: f32) -> Rgb {
    let f = |x: u8, y: u8| (x as f32 * (1.0 - t) + y as f32 * t).round() as u8;
    (f(a.0, b.0), f(a.1, b.1), f(a.2, b.2))
}

fn col_a(c: Rgb, a: f32) -> Color {
    Color::from_rgba8(c.0, c.1, c.2, (a.clamp(0.0, 1.0) * 255.0) as u8)
}

fn hash(n: f64) -> f64 {
    let s = (n * 127.1 + 311.7).sin() * 43758.5453;
    s - s.floor()
}

// ---------- 基本图元 ----------

fn rect(pm: &mut Pixmap, x: f32, y: f32, w: f32, h: f32, c: Rgb, a: f32) {
    let k = rs();
    let (x, y, w, h) = (x * k, y * k, w * k, h * k);
    let mut p = Paint::default();
    p.set_color(col_a(c, a));
    p.anti_alias = true;
    if let Some(r) = tiny_skia::Rect::from_xywh(x, y, w, h) {
        pm.fill_rect(r, &p, Transform::identity(), None);
    }
}

/// 线性多阶渐变背景（自定义配色的 gradient_stops）
fn fill_gradient(pm: &mut Pixmap, w: f32, h: f32, cols: &[String], angle_deg: f32) -> bool {
    let mut stops: Vec<tiny_skia::GradientStop> = Vec::new();
    let n = cols.len().min(8);
    if n < 2 {
        return false;
    }
    for i in 0..n {
        if let Some(rgb) = hex_rgb(&cols[i]) {
            let off = i as f32 / (n - 1) as f32;
            stops.push(tiny_skia::GradientStop::new(
                off,
                tiny_skia::Color::from_rgba8(rgb.0, rgb.1, rgb.2, 255),
            ));
        }
    }
    if stops.len() < 2 {
        return false;
    }
    let a = angle_deg.to_radians();
    let (dx, dy) = (a.cos(), a.sin());
    let half = (w * dx.abs() + h * dy.abs()) * 0.5;
    let cx = w * 0.5;
    let cy = h * 0.5;
    let p0 = tiny_skia::Point::from_xy(cx - dx * half, cy - dy * half);
    let p1 = tiny_skia::Point::from_xy(cx + dx * half, cy + dy * half);
    let shader = match tiny_skia::LinearGradient::new(
        p0, p1, stops, tiny_skia::SpreadMode::Pad, tiny_skia::Transform::identity(),
    ) {
        Some(s) => s,
        None => return false,
    };
    let mut paint = tiny_skia::Paint::default();
    paint.shader = shader;
    if let Some(r) = tiny_skia::Rect::from_xywh(0.0, 0.0, w, h) {
        pm.fill_rect(r, &paint, tiny_skia::Transform::identity(), None);
        return true;
    }
    false
}


fn line(pm: &mut Pixmap, x0: f32, y0: f32, x1: f32, y1: f32, w: f32, c: Rgb, a: f32) {
    let k = rs();
    let (x0, y0, x1, y1, w) = (x0 * k, y0 * k, x1 * k, y1 * k, w * k);
    let mut pb = PathBuilder::new();
    pb.move_to(x0, y0);
    pb.line_to(x1, y1);
    if let Some(path) = pb.finish() {
        let mut p = Paint::default();
        p.set_color(col_a(c, a));
        p.anti_alias = true;
        let st = Stroke {
            width: w,
            line_cap: LineCap::Round,
            ..Default::default()
        };
        pm.stroke_path(&path, &p, &st, Transform::identity(), None);
    }
}

fn circle(pm: &mut Pixmap, cx: f32, cy: f32, r: f32, c: Rgb, a: f32) {
    if r <= 0.0 {
        return;
    }
    let k = rs();
    let (cx, cy, r) = (cx * k, cy * k, r * k);
    let mut pb = PathBuilder::new();
    pb.push_circle(cx, cy, r);
    if let Some(path) = pb.finish() {
        let mut p = Paint::default();
        p.set_color(col_a(c, a));
        p.anti_alias = true;
        pm.fill_path(&path, &p, FillRule::Winding, Transform::identity(), None);
    }
}

fn ring(pm: &mut Pixmap, cx: f32, cy: f32, r: f32, w: f32, c: Rgb, a: f32) {
    let k = rs();
    let (cx, cy, r, w) = (cx * k, cy * k, r * k, w * k);
    let mut pb = PathBuilder::new();
    pb.push_circle(cx, cy, r);
    if let Some(path) = pb.finish() {
        let mut p = Paint::default();
        p.set_color(col_a(c, a));
        p.anti_alias = true;
        let st = Stroke {
            width: w,
            line_cap: LineCap::Round,
            ..Default::default()
        };
        pm.stroke_path(&path, &p, &st, Transform::identity(), None);
    }
}

fn poly(pm: &mut Pixmap, pts: &[(f32, f32)], c: Rgb, a: f32) {
    if pts.len() < 3 {
        return;
    }
    let k = rs();
    let mut pb = PathBuilder::new();
    pb.move_to(pts[0].0 * k, pts[0].1 * k);
    for p in &pts[1..] {
        pb.line_to(p.0 * k, p.1 * k);
    }
    pb.close();
    if let Some(path) = pb.finish() {
        let mut p = Paint::default();
        p.set_color(col_a(c, a));
        p.anti_alias = true;
        pm.fill_path(&path, &p, FillRule::Winding, Transform::identity(), None);
    }
}

/// 扇形（饼）填充：角度从 a0 到 a1（弧度，屏幕坐标顺时针）
fn pie(pm: &mut Pixmap, cx: f32, cy: f32, r: f32, a0: f32, a1: f32, c: Rgb, a: f32) {
    let steps = 64;
    let mut pts = vec![(cx, cy)];
    for i in 0..=steps {
        let t = i as f32 / steps as f32;
        let ang = a0 + (a1 - a0) * t;
        pts.push((cx + r * ang.cos(), cy + r * ang.sin()));
    }
    poly(pm, &pts, c, a);
}

/// 圆弧描边（用于频谱条等）
fn arc_stroke(
    pm: &mut Pixmap,
    cx: f32,
    cy: f32,
    r: f32,
    a0: f32,
    a1: f32,
    w: f32,
    c: Rgb,
    a: f32,
) {
    let steps = 14;
    let k = rs();
    let (cx, cy, r, w) = (cx * k, cy * k, r * k, w * k);
    let mut pb = PathBuilder::new();
    for i in 0..=steps {
        let t = i as f32 / steps as f32;
        let ang = a0 + (a1 - a0) * t;
        let x = cx + r * ang.cos();
        let y = cy + r * ang.sin();
        if i == 0 {
            pb.move_to(x, y);
        } else {
            pb.line_to(x, y);
        }
    }
    if let Some(path) = pb.finish() {
        let mut p = Paint::default();
        p.set_color(col_a(c, a));
        p.anti_alias = true;
        let st = Stroke {
            width: w,
            line_cap: LineCap::Round,
            ..Default::default()
        };
        pm.stroke_path(&path, &p, &st, Transform::identity(), None);
    }
}

// ---------- 文字 ----------

struct Text {
    font: FontVec,
}

impl Text {
    fn new(path: &str) -> Option<Text> {
        let bytes = fs::read(path).ok()?;
        FontVec::try_from_vec(bytes).ok().map(|font| Text { font })
    }

    fn has_char(&self, ch: char) -> bool {
        let f = self.font.as_scaled(PxScale::from(64.0));
        f.glyph_id(ch).0 != 0
    }

    /// 画单个字符（坐标不缩放，内部按 rs() 缩放），返回该字符的步进（未乘 rs）
    fn draw_char(&self, pm: &mut Pixmap, x: f32, y_baseline: f32, size: f32, ch: char, c: Rgb, alpha: f32) -> f32 {
        let k = rs();
        let (x, y_baseline, size) = (x * k, y_baseline * k, size * k);
        let f = self.font.as_scaled(PxScale::from(size));
        let id = f.glyph_id(ch);
        let advance = f.h_advance(id);
        let (cr, cg, cb) = (c.0 as f32 / 255.0, c.1 as f32 / 255.0, c.2 as f32 / 255.0);
        if let Some(glyph) = f.outline_glyph(id.with_scale(size)) {
            let bb = glyph.px_bounds();
            glyph.draw(|gx, gy, cov| {
                if cov <= 0.0 {
                    return;
                }
                let px = (x + bb.min.x + gx as f32).round() as i32;
                let py = (y_baseline + bb.min.y + gy as f32).round() as i32;
                if px < 0 || py < 0 || px >= pm.width() as i32 || py >= pm.height() as i32 {
                    return;
                }
                let a = cov * alpha;
                let idx = (py as u32 * pm.width() + px as u32) as usize * 4;
                let data = pm.data_mut();
                let (sr, sg, sb) = (cr * a, cg * a, cb * a);
                let da = a + (data[idx + 3] as f32 / 255.0) * (1.0 - a);
                if da <= 0.0 {
                    return;
                }
                let inv = 1.0 / da;
                data[idx] = (((sr + data[idx] as f32 / 255.0 * (1.0 - a)) * inv) * 255.0).clamp(0.0, 255.0) as u8;
                data[idx + 1] = (((sg + data[idx + 1] as f32 / 255.0 * (1.0 - a)) * inv) * 255.0).clamp(0.0, 255.0) as u8;
                data[idx + 2] = (((sb + data[idx + 2] as f32 / 255.0 * (1.0 - a)) * inv) * 255.0).clamp(0.0, 255.0) as u8;
                data[idx + 3] = (da * 255.0) as u8;
            });
        }
        advance / k
    }

    fn width(&self, size: f32, s: &str) -> f32 {
        let f = self.font.as_scaled(PxScale::from(size));
        let mut w = 0.0;
        for ch in s.chars() {
            let id = f.glyph_id(ch);
            w += f.h_advance(id);
        }
        w
    }

    /// tracking 单位：em（0.05 = 字距 5% 字号）
    fn draw_tracked(
        &self,
        pm: &mut Pixmap,
        x: f32,
        y_baseline: f32,
        size: f32,
        tracking: f32,
        s: &str,
        c: Rgb,
        alpha: f32,
    ) {
        let k = rs();
        let (x, y_baseline, size) = (x * k, y_baseline * k, size * k);
        let f = self.font.as_scaled(PxScale::from(size));
        let mut caret = x;
        let (cr, cg, cb) = (c.0 as f32 / 255.0, c.1 as f32 / 255.0, c.2 as f32 / 255.0);
        for ch in s.chars() {
            let id = f.glyph_id(ch);
            let glyph = id.with_scale(size);
            if let Some(glyph) = f.outline_glyph(glyph) {
                let bb = glyph.px_bounds();
                let ox = caret;
                let oy = y_baseline;
                glyph.draw(|gx, gy, cov| {
                    if cov <= 0.0 {
                        return;
                    }
                    let px = (ox + bb.min.x + gx as f32).round() as i32;
                    let py = (oy + bb.min.y + gy as f32).round() as i32;
                    if px < 0 || py < 0 || px >= pm.width() as i32 || py >= pm.height() as i32 {
                        return;
                    }
                    let a = cov * alpha;
                    let idx = (py as u32 * pm.width() + px as u32) as usize * 4;
                    let data = pm.data_mut();
                    let (sr, sg, sb) = (cr * a, cg * a, cb * a);
                    let da = a + (data[idx + 3] as f32 / 255.0) * (1.0 - a);
                    if da <= 0.0 {
                        return;
                    }
                    let inv = 1.0 / da;
                    data[idx] = (((sr + data[idx] as f32 / 255.0 * (1.0 - a)) * inv) * 255.0)
                        .clamp(0.0, 255.0) as u8;
                    data[idx + 1] =
                        (((sg + data[idx + 1] as f32 / 255.0 * (1.0 - a)) * inv) * 255.0)
                            .clamp(0.0, 255.0) as u8;
                    data[idx + 2] =
                        (((sb + data[idx + 2] as f32 / 255.0 * (1.0 - a)) * inv) * 255.0)
                            .clamp(0.0, 255.0) as u8;
                    data[idx + 3] = (da * 255.0) as u8;
                });
            }
            caret += f.h_advance(id) + tracking * size;
        }
    }


    fn blend_px(&self, pm: &mut Pixmap, px: i32, py: i32, c: Rgb, cov: f32, multiply: bool) {
        if cov <= 0.0 || px < 0 || py < 0 || px >= pm.width() as i32 || py >= pm.height() as i32 {
            return;
        }
        let idx = (py as u32 * pm.width() + px as u32) as usize * 4;
        let data = pm.data_mut();
        let (sr, sg, sb) = (c.0 as f32 / 255.0, c.1 as f32 / 255.0, c.2 as f32 / 255.0);
        if multiply {
            let f = |dc: u8, sc: f32| ((dc as f32 / 255.0) * (1.0 - cov + cov * sc) * 255.0) as u8;
            data[idx] = f(data[idx], sr);
            data[idx + 1] = f(data[idx + 1], sg);
            data[idx + 2] = f(data[idx + 2], sb);
            return;
        }
        let a = cov;
        let da = a + (data[idx + 3] as f32 / 255.0) * (1.0 - a);
        if da <= 0.0 {
            return;
        }
        let inv = 1.0 / da;
        data[idx] = (((sr * a + data[idx] as f32 / 255.0 * (1.0 - a)) * inv) * 255.0).clamp(0.0, 255.0) as u8;
        data[idx + 1] = (((sg * a + data[idx + 1] as f32 / 255.0 * (1.0 - a)) * inv) * 255.0).clamp(0.0, 255.0) as u8;
        data[idx + 2] = (((sb * a + data[idx + 2] as f32 / 255.0 * (1.0 - a)) * inv) * 255.0).clamp(0.0, 255.0) as u8;
        data[idx + 3] = (da * 255.0) as u8;
    }

    fn draw_tracked_mode(
        &self,
        pm: &mut Pixmap,
        x: f32,
        y_baseline: f32,
        size: f32,
        tracking: f32,
        s: &str,
        c: Rgb,
        alpha: f32,
        multiply: bool,
    ) {
        let k = rs();
        let (x, y_baseline, size) = (x * k, y_baseline * k, size * k);
        let f = self.font.as_scaled(PxScale::from(size));
        let mut caret = x;
        for ch in s.chars() {
            let id = f.glyph_id(ch);
            let glyph = id.with_scale(size);
            if let Some(glyph) = f.outline_glyph(glyph) {
                let bb = glyph.px_bounds();
                let (ox, oy) = (caret, y_baseline);
                glyph.draw(|gx, gy, cov| {
                    let px = (ox + bb.min.x + gx as f32).round() as i32;
                    let py = (oy + bb.min.y + gy as f32).round() as i32;
                    self.blend_px(pm, px, py, c, cov * alpha, multiply);
                });
            }
            caret += f.h_advance(id) + tracking * size;
        }
    }

    /// 以 (caret, baseline) 为锚点画一个字符，并绕字符中心做 scale/rot（treatment 0 用）。
    fn draw_char_xf(
        &self,
        pm: &mut Pixmap,
        caret: f32,
        y_baseline: f32,
        size: f32,
        ch: char,
        scale: f32,
        rot: f32,
        c: Rgb,
        alpha: f32,
    ) {
        let k = rs();
        let (caret, y_baseline, size) = (caret * k, y_baseline * k, size * k);
        let f = self.font.as_scaled(PxScale::from(size));
        let id = f.glyph_id(ch);
        let adv = f.h_advance(id);
        let cx = caret + adv * 0.5;
        let cy = y_baseline - size * 0.34;
        let glyph = id.with_scale(size);
        let (sn, cs) = (rot.sin(), rot.cos());
        if let Some(glyph) = f.outline_glyph(glyph) {
            let bb = glyph.px_bounds();
            glyph.draw(|gx, gy, cov| {
                if cov <= 0.0 {
                    return;
                }
                let lx = caret + bb.min.x + gx as f32 - cx;
                let ly = y_baseline + bb.min.y + gy as f32 - cy;
                let rx = (lx * cs - ly * sn) * scale;
                let ry = (lx * sn + ly * cs) * scale;
                let px = (cx + rx).round() as i32;
                let py = (cy + ry).round() as i32;
                self.blend_px(pm, px, py, c, cov * alpha, false);
            });
        }
    }

    fn draw(&self, pm: &mut Pixmap, x: f32, y: f32, size: f32, s: &str, c: Rgb) {
        self.draw_tracked(pm, x, y, size, 0.0, s, c, 1.0);
    }
}

struct Fonts {
    anton: Option<Text>,
    bold: Option<Text>,
    mono: Option<Text>,
}

impl Fonts {
    fn label_chain(&self) -> Vec<&Text> {
        let mut v: Vec<&Text> = Vec::new();
        if let Some(t) = &self.mono {
            v.push(t);
        }
        if let Some(t) = &self.bold {
            v.push(t);
        }
        if let Some(t) = &self.anton {
            v.push(t);
        }
        v
    }

    fn label_width(&self, size: f32, s: &str) -> f32 {
        let chain = self.label_chain();
        let mut w = 0.0;
        for ch in s.chars() {
            let f = chain.iter().find(|t| t.has_char(ch)).copied().or_else(|| chain.first().copied());
            if let Some(f) = f {
                let sf = f.font.as_scaled(PxScale::from(size));
                w += sf.h_advance(sf.glyph_id(ch));
            }
        }
        w
    }

    fn draw_label(&self, pm: &mut Pixmap, x: f32, y: f32, size: f32, tracking: f32, s: &str, c: Rgb, alpha: f32) {
        let chain = self.label_chain();
        if chain.is_empty() {
            return;
        }
        let mut caret = x;
        for ch in s.chars() {
            let f = *chain.iter().find(|t| t.has_char(ch)).unwrap_or(&chain[0]);
            caret += f.draw_char(pm, caret, y, size, ch, c, alpha) + tracking * size;
        }
    }

    fn load(p: &Project) -> Fonts {
        let cfg = p.fonts.clone().unwrap_or_default();
        let base = "fonts";
        let anton = cfg
            .lyrics
            .as_deref()
            .and_then(Text::new)
            .or_else(|| Text::new(&format!("{base}/Google-Anton-Regular.ttf")))
            .or_else(|| Text::new(r"C:\Windows\Fonts\simhei.ttf"));
        let bold = cfg
            .bold
            .as_deref()
            .and_then(Text::new)
            .or_else(|| Text::new(&format!("{base}/HarmonyOS_Sans_SC_Bold.ttf")))
            .or_else(|| Text::new(r"C:\Windows\Fonts\simhei.ttf"));
        let mono = cfg
            .mono
            .as_deref()
            .and_then(Text::new)
            .or_else(|| Text::new(&format!("{base}/Google-IBMPlexMono-Medium.ttf")))
            .or_else(|| anton.as_ref().map(|_| Text::new(r"C:\Windows\Fonts\simhei.ttf").unwrap()));
        Fonts { anton, bold, mono }
    }
}

// ---------- 节奏 ----------

/// 读数值参数，没有就用默认值
fn pv(p: &Project, k: &str, d: f32) -> f32 {
    *p.params.get(k).unwrap_or(&d)
}

fn period(p: &Project) -> f64 {
    60.0 / p.bpm
}

fn beat_at(p: &Project, t: f64) -> f64 {
    (t - p.phase) / period(p)
}

fn env_at(p: &Project, frame: f64) -> f32 {
    if p.env.is_empty() {
        return 0.0;
    }
    let i = frame.round().max(0.0) as usize;
    let i = i.min(p.env.len() - 1);
    p.env[i] as f32 / 255.0
}

// ---------- 图形（方/圆/三角/半圆），绕自身中心 rotate ----------

fn shape(pm: &mut Pixmap, kind: usize, cx: f32, cy: f32, s: f32, rot: f32, fill: Rgb, a: f32, stroke: Rgb, sw: f32) {
    let (sn, cs) = (rot.sin(), rot.cos());
    let t = |x: f32, y: f32| (cx + x * cs - y * sn, cy + x * sn + y * cs);
    match kind {
        0 => poly(pm, &[t(-s / 2.0, -s / 2.0), t(s / 2.0, -s / 2.0), t(s / 2.0, s / 2.0), t(-s / 2.0, s / 2.0)], fill, a),
        1 => circle(pm, cx, cy, s / 2.0, fill, a),
        2 => poly(pm, &[t(0.0, -s * 0.58), t(s * 0.52, s * 0.34), t(-s * 0.52, s * 0.34)], fill, a),
        _ => pie(pm, cx, cy, s / 2.0, std::f32::consts::PI + rot, std::f32::consts::PI * 2.0 + rot, fill, a),
    }
    if sw > 0.0 {
        match kind {
            0 => {
                let pts = [t(-s / 2.0, -s / 2.0), t(s / 2.0, -s / 2.0), t(s / 2.0, s / 2.0), t(-s / 2.0, s / 2.0)];
                for i in 0..4 {
                    let a0 = pts[i];
                    let a1 = pts[(i + 1) % 4];
                    line(pm, a0.0, a0.1, a1.0, a1.1, sw, stroke, a);
                }
            }
            1 => ring(pm, cx, cy, s / 2.0, sw, stroke, a),
            2 => {
                let pts = [t(0.0, -s * 0.58), t(s * 0.52, s * 0.34), t(-s * 0.52, s * 0.34)];
                for i in 0..3 {
                    let a0 = pts[i];
                    let a1 = pts[(i + 1) % 3];
                    line(pm, a0.0, a0.1, a1.0, a1.1, sw, stroke, a);
                }
            }
            _ => arc_stroke(pm, cx, cy, s / 2.0, std::f32::consts::PI + rot, std::f32::consts::PI * 2.0 + rot, sw, stroke, a),
        }
    }
}

/// 常驻构成：6 组 × 3 个（坐标/尺寸/形状照参考版 bi=bar%6；kind: 0=方 1=圆 2=三角 3=四分圆）
fn persistent_set(bi: i64) -> [(f32, f32, f32, usize, f32); 3] {
    match bi.rem_euclid(6) {
        0 => [(0.26, 0.34, 300.0, 1, 0.0), (0.72, 0.62, 240.0, 0, 0.0), (0.50, 0.82, 180.0, 2, 0.0)],
        1 => [(0.20, 0.70, 340.0, 0, 0.0), (0.78, 0.30, 260.0, 1, 0.0), (0.62, 0.80, 200.0, 3, 0.0)],
        2 => [(0.50, 0.40, 420.0, 3, 0.0), (0.24, 0.78, 200.0, 1, 0.0), (0.80, 0.76, 160.0, 0, 0.0)],
        3 => [(0.30, 0.50, 260.0, 2, 0.0), (0.74, 0.50, 300.0, 1, 0.0), (0.50, 0.22, 180.0, 0, 0.0)],
        4 => [(0.50, 0.60, 380.0, 0, 0.0), (0.20, 0.30, 220.0, 3, 0.0), (0.82, 0.40, 240.0, 1, 0.0)],
        _ => [(0.34, 0.66, 280.0, 1, 0.0), (0.68, 0.34, 320.0, 2, 0.0), (0.50, 0.50, 200.0, 3, 0.0)],
    }
}

/// 按词贪心换行（每行 ≤ max_chars）
fn split_words(text: &str, max_chars: usize) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    let mut cur = String::new();
    for w in text.split_whitespace() {
        let mut word = w.to_string();
        while word.chars().count() > max_chars {
            let mut head = String::new();
            for ch in word.chars().take(max_chars) {
                head.push(ch);
            }
            if cur.is_empty() {
                out.push(head);
            } else {
                out.push(std::mem::take(&mut cur));
                out.push(head);
            }
            word = word.chars().skip(max_chars).collect();
        }
        let cand = if cur.is_empty() { word.clone() } else { format!("{cur} {word}") };
        if cand.chars().count() <= max_chars {
            cur = cand;
        } else {
            if !cur.is_empty() {
                out.push(std::mem::take(&mut cur));
            }
            cur = word;
        }
        if out.len() >= 3 {
            break;
        }
    }
    if !cur.is_empty() && out.len() < 3 {
        out.push(cur);
    }
    out
}

fn spec_at(p: &Project, frame: f64, band: usize) -> f32 {
    let bands = p.bands.max(1) as usize;
    if p.spec.len() < bands {
        return 0.0;
    }
    let total = p.spec.len() / bands;
    let f = (frame.round().max(0.0) as usize).min(total - 1);
    p.spec[f * bands + band.min(bands - 1)] as f32 / 255.0
}

/// 最近一个真实起音的脉冲（指数衰减，与参考 mv3 一致）
fn onset_pulse(p: &Project, frame: f64) -> f32 {
    if p.onsets.is_empty() {
        return 0.0;
    }
    let idx = p.onsets.partition_point(|o| o[0] <= frame);
    if idx == 0 {
        return 0.0;
    }
    let o = p.onsets[idx - 1];
    let age = (frame - o[0]) as f32;
    if age <= 5.0 {
        let strength = o[1] as f32;
        strength * (-age / 4.0).exp()
    } else {
        0.0
    }
}

fn snap_frame(p: &Project, t: f64) -> f64 {
    let f = t * p.fps;
    if p.onsets.is_empty() {
        return f.round();
    }
    let mut best = f.round();
    let mut bd = f64::MAX;
    for o in &p.onsets {
        let d = (o[0] - f).abs();
        if d < bd {
            bd = d;
            best = o[0];
        }
    }
    if bd <= 6.0 {
        best
    } else {
        f.round()
    }
}

fn in_blank(t: f64) -> bool {
    (t > 15.0 && t < 29.744) || (t > 45.0 && t < 74.88)
}

/// 居中的整圈环形频谱（48 段左右镜像 = 96 根）
fn spectrum(pm: &mut Pixmap, p: &Project, gf: f64, w: f32, h: f32, accent: Rgb) {
    let cx = w / 2.0;
    let cy = h / 2.0;
    let r0 = pv(p, "spec_radius", 236.0);
    let half = p.bands.max(1) as usize;
    let n = half * 2;
    let frame = gf.round();
    for i in 0..n {
        let band = if i < half { i } else { half - 1 - (i - half) };
        let v = spec_at(p, frame, band);
        let a = (i as f32 / n as f32) * std::f32::consts::TAU - std::f32::consts::FRAC_PI_2;
        let len = 8.0 + v.powf(1.45) * pv(p, "spec_len", 160.0);
        let lw = (3.0 + v.powf(1.2) * 3.2) * pv(p, "spec_width", 1.0);
        let x0 = cx + a.cos() * r0;
        let y0 = cy + a.sin() * r0;
        let x1 = cx + a.cos() * (r0 + len);
        let y1 = cy + a.sin() * (r0 + len);
        line(pm, x0, y0, x1, y1, lw, accent, (0.20 + v * 0.36) * pv(p, "spec_alpha", 1.0));
    }
}

/// 高亮前缀的字符数：逐词模式按整词边界取，逐字模式按宽度比例取。
fn highlight_chars(text: &str, prog: f32, lw: f32, by_word: bool, anton: &Text, size: f32) -> usize {
    let p = prog.clamp(0.0, 1.0);
    if by_word {
        let words: Vec<&str> = text.split_whitespace().collect();
        if words.is_empty() {
            return 0;
        }
        let k = ((p * words.len() as f32) as usize).min(words.len());
        let mut n = 0usize;
        for (i, w) in words.iter().enumerate().take(k) {
            n += w.chars().count();
            if i + 1 < k {
                n += 1; // 空格
            }
        }
        n
    } else {
        let mut n = 0usize;
        let mut wsum = 0.0f32;
        for ch in text.chars() {
            let adv = {
                use ab_glyph::ScaleFont;
                let f = anton.font.as_scaled(PxScale::from(size));
                f.h_advance(f.glyph_id(ch))
            };
            if wsum + adv > p * lw {
                break;
            }
            n += 1;
            wsum += adv;
        }
        n
    }
}

fn draw_lyric_body(
    pm: &mut Pixmap,
    p: &Project,
    fonts: &Fonts,
    t_raw: f64,
    gf: f64,
    w: f32,
    h: f32,
    ink: Rgb,
    bg: Rgb,
    accent: Rgb,
    show_zh: bool,
) {
    // 选句：最后一个 t <= t_raw
    let mut idx: i64 = -1;
    for (i, l) in p.lyrics.iter().enumerate() {
        if l.t <= t_raw + 1e-9 {
            idx = i as i64;
        }
    }
    if idx < 0 {
        return;
    }
    let line = &p.lyrics[idx as usize];
    if t_raw >= end_t(p) {
        return;
    }
    if p.lyrics_builtin {
        if in_blank(t_raw) {
            return;
        }
    } else {
        // 导入歌词：一句最多显示 min(到下一句, lyric_hold) 秒，空拍自然留白
        let next_t = p
            .lyrics
            .get(idx as usize + 1)
            .map(|l| l.t)
            .unwrap_or(1.0e9);
        let hold = pv(p, "lyric_hold", 6.0).max(0.5) as f64;
        if t_raw - line.t > (next_t - line.t).min(hold) {
            return;
        }
    }
    let anton = match &fonts.anton {
        Some(f) => f,
        None => return,
    };
    let line_age = gf - snap_frame(p, line.t);

    // 中文歌词（导入的 LRC 只有中文、没有英文对照）要用 CJK 字体，否则 Anton 全是豆腐块
    let cjk_main = line.en.chars().any(is_cjk_char);
    let anton: &Text = if cjk_main {
        fonts.bold.as_ref().unwrap_or(anton)
    } else {
        anton
    };

    let mut lines = split_words(&line.en.replace(' ', "\u{00A0}"), 20);
    if lines.is_empty() {
        return;
    }
    let maxlen = lines.iter().map(|l| l.chars().filter(|c| *c != '\u{00A0}').count()).max().unwrap_or(1);
    let size = if maxlen <= 10 {
        150.0
    } else if maxlen <= 16 {
        116.0
    } else if maxlen <= 24 {
        94.0
    } else {
        78.0
    };
    let mut size = size * pv(p, "lyric_scale", 1.0);
    if cjk_main {
        size *= 0.86;
    }
    // 中日韩/假名是等宽全角，按字数估宽会顶出画面：按实测宽度再缩一档
    {
        let mut guard = 0;
        while guard < 14 {
            let max_w = lines
                .iter()
                .map(|l| anton.width(size, l))
                .fold(0.0f32, f32::max);
            if max_w <= w * 0.88 || size <= 42.0 {
                break;
            }
            size *= 0.92;
            guard += 1;
        }
    }
    let lh = size * 1.12;
    let total_chars: usize = lines.iter().map(|l| l.chars().count()).sum();
    let beat_frames = (period(p) * p.fps) as f32;
    let stagger = (beat_frames / 2.0).min(9.0 / (total_chars.max(4) + 1) as f32);
    let treatment_raw = idx.rem_euclid(5);
    let treatment = if total_chars > 32 && treatment_raw == 0 { 4 } else { treatment_raw };

    let cx = w / 2.0;
    // 布局守卫：长歌词/多行时把文字块限制在安全区内，避免压住四角小字与角标
    let block_h = lines.len() as f32 * lh + size * 0.4;
    let guard_on = pv(p, "layout_guard", 1.0) >= 0.5;
    let top_safe = h * 0.10;
    let bot_safe = h * 0.84;
    let mut cy = h / 2.0;
    if guard_on {
        if cy - block_h * 0.5 < top_safe {
            cy = top_safe + block_h * 0.5;
        }
        if cy + block_h * 0.5 > bot_safe {
            cy = bot_safe - block_h * 0.5;
        }
    }
    let mut max_text_w = 0.0f32;
    for l in &lines {
        max_text_w = max_text_w.max(anton.width(size, l));
    }
    // treatment 1：色块紧贴文字（参考是 inline-block + padding 0.16em/0.38em）
    let t1_w = (max_text_w + size * 0.76).min(w - 40.0);
    let t1_h = lines.len() as f32 * lh - size * 0.12 + size * 0.32;
    // treatment 2/3：ink 底板（参考公式）
    let plate_w = (w - 80.0).min(maxlen as f32 * size * 1.02 + size * 0.9);
    let plate_h = lines.len() as f32 * lh + size * 0.4;
    let text_top = cy - (lines.len() as f32 * lh) * 0.5;

    for (li, l) in lines.iter().enumerate() {
        let lw = anton.width(size, l);
        let bx = cx - lw / 2.0;
        let by = text_top + size * 0.78 + li as f32 * lh;
        let line_age_i = line_age - li as f64 * stagger as f64 * 3.0;
        match treatment {
            1 => {
                if li == 0 {
                    rect(pm, cx - t1_w / 2.0, cy - t1_h * 0.5 - size * 0.06, t1_w, t1_h, accent, 1.0);
                }
                anton.draw_tracked_mode(pm, bx, by, size, 0.005, l, bg, 1.0, false);
            }
            2 | 3 => {
                anton.draw_tracked_mode(pm, bx - 4.0, by + 3.0, size, 0.005, l, RED, 0.38, true);
                anton.draw_tracked_mode(pm, bx + 4.0, by - 3.0, size, 0.005, l, BLU, 0.38, true);
                anton.draw_tracked_mode(pm, bx, by, size, 0.005, l, ink, 1.0, false);
            }
            4 => {
                let prog = ((line_age_i / 5.0) as f32).clamp(0.0, 1.0);
                let p3 = 1.0 - (1.0 - prog).powi(2);
                let dx = if li % 2 == 0 { -1.0 } else { 1.0 } * 200.0 * (1.0 - p3);
                anton.draw_tracked_mode(pm, bx + dx, by, size, 0.005, l, ink, 1.0, false);
            }
            _ => {
                // treatment 0：逐字砸进
                let by_word = pv(p, "lyric_by_word", 1.0) >= 0.5;
                let kara_on = pv(p, "lyric_karaoke", 0.0) >= 0.5;
                let hl_n = if kara_on {
                    let next_t = p
                        .lyrics
                        .get(idx as usize + 1)
                        .map(|l| l.t)
                        .unwrap_or(line.t + 2.5);
                    let dur = (next_t - line.t).clamp(0.6, 8.0);
                    let prog = ((line_age / dur) as f32).clamp(0.0, 1.0);
                    highlight_chars(l, prog, anton.width(size, l), by_word, anton, size)
                } else {
                    0
                };
                let mut caret = bx;
                let mut gi = 0usize;
                for ch in l.chars() {
                    let adv = {
                        use ab_glyph::ScaleFont;
                        let f = anton.font.as_scaled(PxScale::from(size));
                        f.h_advance(f.glyph_id(ch))
                    };
                    let prog = ((line_age - gi as f64 * stagger as f64) / 3.0) as f32;
                    let pr = prog.clamp(0.0, 1.0);
                    if pr > 0.0 {
                        let in3 = pr * pr * pr;
                        let sc = 1.0 + 0.55 * (1.0 - in3);
                        let rot = if gi % 2 == 0 { -1.0 } else { 1.0 } * 9.0f32.to_radians() * (1.0 - in3);
                        let c = if gi < hl_n { accent } else { ink };
                        anton.draw_char_xf(pm, caret, by, size, ch, sc, rot, c, 1.0);
                    }
                    caret += adv + size * 0.04;
                    gi += 1;
                }
            }
        }
    }

    // 逐字高亮（karaoke）：按行时长把已唱部分用 accent 覆盖
    if pv(p, "lyric_karaoke", 0.0) >= 0.5 && treatment != 1 {
        let next_t = p
            .lyrics
            .get(idx as usize + 1)
            .map(|l| l.t)
            .unwrap_or(line.t + 2.5);
        let dur = (next_t - line.t).clamp(0.6, 8.0);
        let prog = ((line_age / dur) as f32).clamp(0.0, 1.0);
        let by_word = pv(p, "lyric_by_word", 1.0) >= 0.5;
        for (li, l) in lines.iter().enumerate() {
            let lw = anton.width(size, l);
            let bx = cx - lw / 2.0;
            let by = text_top + size * 0.78 + li as f32 * lh;
            let n = highlight_chars(l, prog, lw, by_word, anton, size);
            let prefix: String = l.chars().take(n).collect();
            if !prefix.is_empty() {
                let hl = if treatment == 1 { bg } else { accent };
                anton.draw_tracked_mode(pm, bx, by, size, 0.005, &prefix, hl, 1.0, false);
            }
        }
    }

    // 「阴影」= treatment 2/3 的三色套印；其它 treatment 无底板/无阴影

    // 中文条（只有存在 zh 时）
    if let Some(bold) = &fonts.bold {
        if show_zh && !line.zh.is_empty() {
            let zh_size = (size * 0.30).round();
            let tw = bold.width(zh_size, &line.zh);
            let pad_x = zh_size * 0.8;
            let pad_y = zh_size * 0.34;
            let bw = tw + pad_x * 2.0;
            let bh = zh_size + pad_y * 2.0;
            let bx = cx - bw / 2.0;
            let by = h - 96.0 - bh;
            let show = ((line_age - 1.0) / 6.0).clamp(0.0, 1.0) as f32;
            let dy = if show < 1.0 { 24.0 * (1.0 - show) } else { 0.0 };
            rect(pm, bx, by + dy, bw, bh, ink, 1.0);
            let tx = cx - tw / 2.0;
            bold.draw_tracked_mode(pm, tx, by + dy + pad_y + zh_size * 0.82, zh_size, 0.04, &line.zh, bg, 1.0, false);
        }
    }
}


// ---------- 附加特效 ----------

/// 斜纹底纹：45° 平行细线
fn hatch(pm: &mut Pixmap, w: f32, h: f32, c: Rgb, a: f32, step: f32) {
    let mut x = -h;
    while x < w + h {
        line(pm, x, 0.0, x + h, h, 1.0, c, a);
        x += step;
    }
}

/// 暗角：四边向内叠 48 层
fn vignette(pm: &mut Pixmap, w: f32, h: f32, c: Rgb, strength: f32, depth: f32) {
    let layers = 48.0;
    let mut k = 0.0;
    while k < layers {
        let e = k / layers;
        let alpha = strength * (1.0 - e) * (1.0 - e);
        let inset = e * depth;
        let bw = 7.0;
        rect(pm, 0.0, inset, w, bw, c, alpha);
        rect(pm, 0.0, h - inset - bw, w, bw, c, alpha);
        rect(pm, inset, 0.0, bw, h, c, alpha);
        rect(pm, w - inset - bw, 0.0, bw, h, c, alpha);
        k += 1.0;
    }
}

/// 扫描线：每 3px 一条
fn scanlines(pm: &mut Pixmap, w: f32, h: f32, c: Rgb, gap: f32, alpha: f32) {
    let mut y = 0.0;
    while y < h {
        line(pm, 0.0, y, w, y, 1.0, c, alpha);
        y += gap.max(1.0);
    }
}

/// 网点叠加：整体再铺一层大网点
fn halftone_wash(pm: &mut Pixmap, w: f32, h: f32, c: Rgb, gap: f32, alpha: f32) {
    let gap = gap.max(6.0);
    let mut y = gap * 0.7;
    while y < h {
        let mut x = gap * 0.7;
        while x < w {
            let r = 1.2 + 4.0 * hash((x * 0.021 + y * 0.017) as f64) as f32;
            circle(pm, x, y, r, c, alpha);
            x += gap;
        }
        y += gap;
    }
}

/// 拍点冲击环：起音瞬间从中心扩散一圈
fn impact_ring(pm: &mut Pixmap, w: f32, h: f32, c: Rgb, pulse: f32, max_r: f32, strength: f32) {
    if pulse <= 0.01 {
        return;
    }
    let e = 1.0 - pulse.clamp(0.0, 1.0);
    let r = max_r * 0.4 + max_r * 0.6 * e;
    ring(pm, w * 0.5, h * 0.5, r, 6.0 + 14.0 * e, c, strength * pulse);
}

/// 拍点闪白：强起音叠一层极淡的纸色
fn beat_flash(pm: &mut Pixmap, w: f32, h: f32, pap: Rgb, pulse: f32, strength: f32) {
    if pulse > 0.02 {
        rect(pm, 0.0, 0.0, w, h, pap, strength * pulse);
    }
}

/// 扫光：一条斜向亮带按小节扫过
fn light_sweep(pm: &mut Pixmap, w: f32, h: f32, c: Rgb, bar_local: f32, width: f32, alpha: f32) {
    let e = (bar_local / 4.0).clamp(0.0, 1.0);
    let cx = -h * 0.6 + (w + h * 1.2) * e;
    let bw = h * width;
    let pts = [
        (cx, 0.0),
        (cx + bw, 0.0),
        (cx + bw + h, h),
        (cx + h, h),
    ];
    poly(pm, &pts, c, alpha);
}

/// 上下遮幅
fn letterbox(pm: &mut Pixmap, w: f32, h: f32, frac: f32) {
    let bar = h * frac;
    rect(pm, 0.0, 0.0, w, bar, (0, 0, 0), 1.0);
    rect(pm, 0.0, h - bar, w, bar, (0, 0, 0), 1.0);
}

fn draw_labels(pm: &mut Pixmap, fonts: &Fonts, w: f32, h: f32, ink: Rgb, p: &Project) {
    if !fonts.label_chain().is_empty() {
        let size = pv(p, "label_size", 28.0);
        let inset = pv(p, "label_inset", 104.0);
        let tr = 0.05;
        let total = p.frames as f64 / p.fps.max(1e-6);
        let mm = (total / 60.0) as i64;
        let ss = (total - mm as f64 * 60.0) as i64;
        let title = p
            .title
            .clone()
            .unwrap_or_else(|| "BEATSYNC".to_string())
            .to_uppercase();
        let artist = p
            .artist
            .clone()
            .unwrap_or_default()
            .to_uppercase();
        let album = p.album.clone().unwrap_or_default();
        let year = p.year.clone().unwrap_or_default();
        let corner_br = if !album.is_empty() && !year.is_empty() {
            format!("{} · {}", album, year)
        } else if !album.is_empty() {
            album
        } else if !year.is_empty() {
            format!("{} · {:02}:{:02}", year, mm, ss)
        } else {
            format!("{:02}:{:02}", mm, ss)
        };
        let texts: [(String, usize); 4] = [
            (title, 0),
            (artist, 1),
            (format!("{:.0} BPM · 4/4 · {:.0}FPS", p.bpm, p.fps), 2),
            (corner_br, 3),
        ];
        for (s, i) in &texts {
            let s = s.as_str();
            let tw = fonts.label_width(size * (1.0 + tr), s);
            let (x, y) = match i {
                0 => (inset, 62.0),
                1 => (w - inset, 62.0),
                2 => (inset, h - 40.0),
                _ => (w - inset, h - 40.0),
            };
            let x = if matches!(i, 1 | 3) { x - tw } else { x };
            fonts.draw_label(pm, x, y, size, tr, s, ink, 1.0);
        }
    }
}

include!("alt_styles.rs");

// ---------- 主渲染 ----------


// ---------- 附加特效层（v1.6.1） ----------


/// 按行分块并行处理整帧缓冲区（每帧调用一次，线程数取可用核数，行内闭包可读共享 src）。
fn par_rows(out: &mut [u8], row_bytes: usize, f: impl Fn(usize, &mut [u8]) + Sync + Send) {
    let total = out.len() / row_bytes.max(1);
    let nthreads = std::thread::available_parallelism()
        .map(|v| v.get())
        .unwrap_or(4)
        .clamp(1, 10)
        .min(total.max(1));
    if total < 96 || nthreads == 1 {
        for (y, row) in out.chunks_mut(row_bytes).enumerate() {
            f(y, row);
        }
        return;
    }
    let chunk = total.div_ceil(nthreads);
    let fref = &f;
    std::thread::scope(|scope| {
        for (i, band) in out.chunks_mut(chunk * row_bytes).enumerate() {
            let base = i * chunk;
            scope.spawn(move || {
                for (k, row) in band.chunks_mut(row_bytes).enumerate() {
                    fref(base + k, row);
                }
            });
        }
    });
}

fn shake_pixels(pm: &mut Pixmap, dx: i32, dy: i32) {
    if dx == 0 && dy == 0 {
        return;
    }
    let w = pm.width() as usize;
    let h = pm.height() as usize;
    let row = w * 4;
    let src = pm.data().to_vec();
    let mut out = vec![0u8; src.len()];
    let (w_i, h_i) = (w as i32, h as i32);
    let (dx, dy) = (dx, dy);
    par_rows(&mut out, row, |y, drow| {
        let sy = (y as i32 - dy).clamp(0, h_i - 1) as usize;
        let srow = &src[sy * row..sy * row + row];
        for x in 0..w {
            let sx = (x as i32 - dx).clamp(0, w_i - 1) as usize;
            drow[x * 4..x * 4 + 4].copy_from_slice(&srow[sx * 4..sx * 4 + 4]);
        }
    });
    pm.data_mut().copy_from_slice(&out);
}

fn zoom_frame(pm: &mut Pixmap, scale: f32) {
    if (scale - 1.0).abs() < 0.0005 {
        return;
    }
    let w = pm.width() as usize;
    let h = pm.height() as usize;
    let row = w * 4;
    let src = pm.data().to_vec();
    let mut out = vec![0u8; src.len()];
    let cx = (w as f32 - 1.0) * 0.5;
    let cy = (h as f32 - 1.0) * 0.5;
    let inv = 1.0 / scale;
    let mut xs = vec![0usize; w];
    for (x, v) in xs.iter_mut().enumerate() {
        *v = ((x as f32 - cx) * inv + cx).round().clamp(0.0, (w - 1) as f32) as usize;
    }
    par_rows(&mut out, row, |y, drow| {
        let sy = ((y as f32 - cy) * inv + cy).round().clamp(0.0, (h - 1) as f32) as usize;
        let srow = &src[sy * row..sy * row + row];
        for (x, sx) in xs.iter().enumerate() {
            drow[x * 4..x * 4 + 4].copy_from_slice(&srow[sx * 4..sx * 4 + 4]);
        }
    });
    pm.data_mut().copy_from_slice(&out);
}

fn rgb_split(pm: &mut Pixmap, px: i32, strength: f32) {
    if px <= 0 || strength <= 0.0 {
        return;
    }
    let w = pm.width() as usize;
    let h = pm.height() as usize;
    let row = w * 4;
    let src = pm.data().to_vec();
    let mut out = vec![0u8; src.len()];
    let (w_i, keep) = (w as i32, 1.0 - strength);
    par_rows(&mut out, row, |_y, drow| {
        let srow = &src[_y * row.._y * row + row];
        for x in 0..w {
            let xr = (x as i32 + px).clamp(0, w_i - 1) as usize;
            let xb = (x as i32 - px).clamp(0, w_i - 1) as usize;
            let i = x * 4;
            let a = srow[i + 3];
            let rr = (srow[i] as f32 * keep + srow[xr * 4] as f32 * strength) as u8;
            let bb = (srow[i + 2] as f32 * keep + srow[xb * 4 + 2] as f32 * strength) as u8;
            drow[i] = rr.min(a);
            drow[i + 1] = srow[i + 1].min(a);
            drow[i + 2] = bb.min(a);
            drow[i + 3] = a;
        }
    });
    pm.data_mut().copy_from_slice(&out);
}

fn glitch_slices(pm: &mut Pixmap, frame: u32, pulse: f32, bands: i32, amt: f32, rate: f32) {
    let w = pm.width() as usize;
    let h = pm.height() as usize;
    let bands = bands.max(2) as usize;
    let bh = (h / bands).max(1);
    if hash(frame as f64 * 0.731) as f32 > 0.35 + rate.clamp(0.0, 1.0) * 0.5 + pulse * 0.4 {
        return;
    }
    let row = w * 4;
    let src = pm.data().to_vec();
    let mut out = vec![0u8; src.len()];
    let mut offs = vec![0i32; bands];
    for (b, o) in offs.iter_mut().enumerate() {
        *o = ((hash(frame as f64 * 7.7 + b as f64 * 3.1) as f32 - 0.5) * 2.0 * amt
            * (0.4 + pulse)) as i32;
    }
    let offs = offs;
    par_rows(&mut out, row, |y, drow| {
        let b = (y / bh).min(bands - 1);
        let off = offs[b];
        let srow = &src[y * row..y * row + row];
        if off == 0 {
            drow.copy_from_slice(srow);
            return;
        }
        let shift = (off.rem_euclid(w as i32)) as usize * 4;
        let tail = row - shift;
        drow[..tail].copy_from_slice(&srow[shift..]);
        drow[tail..].copy_from_slice(&srow[..shift]);
    });
    pm.data_mut().copy_from_slice(&out);
}

fn drawn_waveform(pm: &mut Pixmap, p: &Project, frame: u32, ink: Rgb, accent: Rgb) {
    let bands = p.bands.max(1) as usize;
    let need = (frame as usize + 1) * bands;
    if p.spec.len() < need {
        return;
    }
    let row = &p.spec[frame as usize * bands..need];
    let w = p.width as f32;
    let h = p.height as f32;
    let bh = pv(p, "wave_h", 110.0);
    let gap = 4.0;
    let bw = ((w - 40.0 - (bands as f32 - 1.0) * gap) / bands as f32).max(1.0);
    let base = h - 14.0;
    for i in 0..bands {
        let v = row[i] as f32 / 255.0;
        let hh = (v * bh).max(2.0);
        let c = if i % 4 == 0 { accent } else { ink };
        rect(pm, 20.0 + i as f32 * (bw + gap), base - hh, bw, hh, c, 0.80);
    }
}

fn drawn_particles(pm: &mut Pixmap, p: &Project, frame: u32, ink: Rgb, accent: Rgb) {
    let fps = p.fps.max(1.0);
    let t = frame as f32 / fps as f32;
    let mut n_f = pv(p, "particle_count", 18.0).clamp(2.0, 80.0);
    if pv(p, "particles_adaptive", 1.0) >= 0.5 {
        let d = onset_density(p, frame as f64, p.fps * 0.5) as f32;
        n_f = (n_f * (0.45 + 0.16 * d)).clamp(2.0, 80.0);
    }
    let n = n_f as i32;
    let size = pv(p, "particle_size", 10.0);
    let life = 0.9f32;
    let w = p.width as f32;
    let h = p.height as f32;
    for (oi, o) in p.onsets.iter().enumerate() {
        let ot = (o[0] / fps) as f32;
        let age = t - ot;
        if age < 0.0 || age > life {
            continue;
        }
        let strength = (o[1] as f32).clamp(0.3, 1.0);
        for i in 0..n {
            let seed = oi as f64 * 17.3 + i as f64 * 3.7;
            let ang = std::f32::consts::TAU * hash(seed) as f32;
            let spd = (120.0 + 420.0 * hash(seed * 2.1) as f32)
                * (0.6 + 0.5 * hash(seed * 3.7) as f32);
            let cx = w * (0.18 + 0.64 * hash(seed * 5.3) as f32);
            let cy = h * (0.28 + 0.40 * hash(seed * 7.1) as f32);
            let x = cx + ang.cos() * spd * age;
            let y = cy + ang.sin() * spd * age + 620.0 * age * age;
            let remain = (1.0 - age / life).max(0.0);
            let a = remain * 0.85 * strength;
            let s = size * (0.6 + 0.9 * hash(seed * 9.9) as f32) * (1.0 - (1.0 - remain) * 0.4);
            let c = if i % 3 == 0 { accent } else { ink };
            rect(pm, x - s * 0.5, y - s * 0.5, s, s * 0.62, c, a);
        }
    }
}

fn drawn_dust(pm: &mut Pixmap, t: f32, w: f32, h: f32, ink: Rgb, count: f32) {
    let n = count.clamp(4.0, 200.0) as i32;
    for i in 0..n {
        let seed = i as f64;
        let speed = 14.0 + 26.0 * hash(seed * 1.31) as f32;
        let x = w * (0.04 + 0.92 * hash(seed * 3.17) as f32)
            + (t * 9.0 + hash(seed * 5.3) as f32 * 6.28).sin() * 14.0;
        let y = (h * hash(seed * 7.7) as f32 - t * speed).rem_euclid(h);
        let s = 2.0 + 3.0 * hash(seed * 9.1) as f32;
        circle(pm, x, y, s, ink, 0.20 + 0.20 * hash(seed * 11.3) as f32);
    }
}

fn load_cover(c: &Cover) -> Option<Pixmap> {
    let data = std::fs::read(&c.path).ok()?;
    let n = (c.w as usize) * (c.h as usize) * 4;
    if data.len() != n {
        return None;
    }
    Pixmap::from_vec(data, IntSize::from_wh(c.w, c.h).unwrap())
}

/// 封面层：占画面 `scale` 比例（1=铺满），按比例裁切居中，可平移/半透明。
fn draw_cover_bg(pm: &mut Pixmap, w: f32, h: f32, src: &Pixmap, scale: f32, alpha: f32, ox: f32, oy: f32) {
    let sw = src.width() as f32;
    let sh = src.height() as f32;
    if sw <= 0.0 || sh <= 0.0 {
        return;
    }
    let s = scale.clamp(0.15, 1.6);
    let k = ((w * s) / sw).max((h * s) / sh);
    let dw = sw * k;
    let dh = sh * k;
    let dx = (w - dw) * 0.5 + ox * w;
    let dy = (h - dh) * 0.5 + oy * h;
    let ts = Transform::from_scale(k, k).post_translate(dx, dy);
    let paint = PixmapPaint { opacity: alpha.clamp(0.0, 1.0), ..PixmapPaint::default() };
    pm.draw_pixmap(0, 0, src.as_ref(), &paint, ts, None);
}

fn render_frame(p: &Project, frame: u32, fonts: &Fonts) -> Pixmap {
    let w = p.width as f32;
    let h = p.height as f32;
    let k = rs();
    let mut pm = match Pixmap::new(
        (p.width as f32 * k).round().max(1.0) as u32,
        (p.height as f32 * k).round().max(1.0) as u32,
    ) {
        Some(pm) => pm,
        None => return Pixmap::new(p.width, p.height).unwrap(),
    };
    let t_raw = frame as f64 / p.fps;
    let gf = frame as f64;
    let per = period(p);
    let beat = beat_at(p, t_raw);
    let bar = (beat / 4.0).floor() as i64;
    let bar_local = (beat - bar as f64 * 4.0) as f32;
    let global_style = p.style.clone().unwrap_or_else(|| "bauhaus".to_string());
    let global_palette = p.palette.clone();
    // 取「当前时间所在的最后一段」，段内空字段=跟随全局（而不是继承上一段）。
    // 之前的写法是逐段累加覆盖，导致后面的「跟随全局」清不掉前面的配色。
    let mut cur_sec = None;
    for sec in &p.sections {
        if t_raw + 1e-9 >= sec.start && cur_sec.map_or(true, |s: &Section| sec.start >= s.start) {
            cur_sec = Some(sec);
        }
    }
    let style_owned = match cur_sec.and_then(|s| s.style.as_ref()) {
        Some(st) if !st.is_empty() => st.clone(),
        _ => global_style,
    };
    let palette_owned = match cur_sec.and_then(|s| s.palette.as_ref()) {
        Some(pl) if !pl.is_empty() => Some(pl.clone()),
        _ => global_palette,
    };
    let style = style_owned.as_str();
    let pal = palette_of(style, palette_owned.as_deref());
    let bi = bg_variant(pal, bar.rem_euclid(10) as usize);
        let custom_cols = p.palette_colors.clone().unwrap_or_default();
    let (bg, ink, accent) = palette_schemes(pal, &custom_cols)[bar.rem_euclid(5) as usize];
    let lay = lay_of(style);
    let ly = match cur_sec.and_then(|s| s.layers.as_ref()) {
        Some(l) => l.clone(),
        None => p.layers.clone(),
    };
    let pulse = onset_pulse(p, gf);
    let beat_frames = (per * p.fps) as f32;
    let beat_local2 = ((beat - beat.floor()) * per * p.fps) as f32;

    let mut bg_done = false;
    if pal == "custom" && pv(&p, "gradient_on", 1.0) >= 0.5 && p.gradient_stops.len() >= 2 {
        bg_done = fill_gradient(&mut pm, w, h, &p.gradient_stops, p.gradient_angle);
    }
    if !bg_done {
        rect(&mut pm, 0.0, 0.0, w, h, bg, 1.0);
    }
    // 封面层（独立图层：大小/透明度/偏移可调，不再绑定片头）
    if ly.cover {
        if let Some(cv) = &p.cover {
            if let Some(src) = load_cover(cv) {
                draw_cover_bg(
                    &mut pm, w, h, &src,
                    pv(p, "cover_scale", 1.0), pv(p, "cover_alpha", 0.55),
                    pv(p, "cover_x", 0.0), pv(p, "cover_y", 0.0),
                );
            }
        }
    }
    if ly.spectrum {
        spectrum(&mut pm, p, gf, w, h, accent);
    }

    // 开头 3 秒：网格 + 三个小图形（参考版如此），但不再提前 return，歌词照常从 1.128s 进入
    let intro = ly.intro && t_raw < 3.0;
    // 开场标题期间（0~0.9s）不画歌词，避免标题和第一句叠在一起
    let intro_title = intro && t_raw < 0.9;
    if intro {
        if lay == Lay::Bauhaus {
            grid(&mut pm, w, h, ink, 0.16);
            let intro_shapes: [(f32, f32, f32, usize); 3] = [(0.11, 0.20, 110.0, 1), (0.88, 0.74, 120.0, 0), (0.20, 0.86, 96.0, 2)];
            for (i, s) in intro_shapes.iter().enumerate() {
                let fill = if i == 0 { accent } else { ink };
                shape(&mut pm, s.3, s.0 * w, s.1 * h, s.2, 0.0, fill, 1.0, fill, 0.0);
            }
            if ly.toss {
                draw_toss(&mut pm, p, frame, ink, PAPER);
            }
        } else {
            draw_bg_alt(&mut pm, lay, w, h, ink, accent, bar, t_raw);
        }
        if intro_title {
            if lay == Lay::Bauhaus {
                let title = p.title.as_deref().map(str::trim).filter(|s| !s.is_empty()).unwrap_or("BEATSYNC");
                let artist = p.artist.as_deref().map(str::trim).unwrap_or("");
                if let Some(anton) = &fonts.anton {
                    let mut size = 132.0f32;
                    // 长标题自动缩到画面 86% 宽以内
                    while size > 44.0 && anton.width(size, title) > w * 0.86 {
                        size *= 0.92;
                    }
                    let tw = anton.width(size, title);
                    anton.draw_tracked_mode(&mut pm, (w - tw) / 2.0, h / 2.0 + size * 0.2, size, 0.01, title, ink, 1.0, false);
                }
                if !artist.is_empty() {
                    if let Some(bold) = &fonts.bold {
                        let size = 34.0;
                        let tw = bold.width(size * 1.42, artist);
                        bold.draw_tracked_mode(&mut pm, (w - tw) / 2.0, h / 2.0 + 96.0, size, 0.42, artist, accent, 1.0, false);
                    }
                }
            } else {
                draw_title_alt(&mut pm, fonts, p, lay, w, h, ink, bg, accent);
            }
        }
    }

    // 背景变体 bar%6（intro 段已画网格，跳过变体以免盖住开场图形）
    if !intro && ly.bg {
        match if lay == Lay::Bauhaus { bi } else { 99 } {
        99 => draw_bg_alt(&mut pm, lay, w, h, ink, accent, bar, t_raw),
        6 => {
            // 6：错位色块棋盘（每小节 2 块）
            let n = 2 + (bar.rem_euclid(3) as usize);
            for i in 0..n {
                let hh = h * (0.16 + 0.10 * hash(bar as f64 * 3.1 + i as f64) as f32);
                let y = h * hash(bar as f64 * 5.7 + i as f64 * 2.3) as f32;
                let c = if i % 2 == 0 { accent } else { ink };
                rect(&mut pm, 0.0, y, w, hh, c, 0.10);
            }
        }
        7 => {
            // 7：斜向宽色带（对角切分感）
            if bar % 2 == 0 {
                line(&mut pm, 0.0, h, w, 0.0, w * 0.55, accent, 0.14);
            } else {
                line(&mut pm, 0.0, 0.0, w, h, w * 0.55, accent, 0.14);
            }
        }
        8 => {
            // 8：同心细环
            let cx = w * 0.5;
            let cy = h * 0.5;
            for i in 0..3 {
                let r = 240.0 + i as f32 * 130.0;
                ring(&mut pm, cx, cy, r, 2.0, accent, 0.22);
            }
        }
        _ => {
            // 9：大点阵
            let step = 64.0;
            let mut y = step * 0.5;
            while y < h {
                let mut x = step * 0.5;
                while x < w {
                    let r = if ((x / step) as i32 + (y / step) as i32) % 2 == 0 { 2.5 } else { 4.5 };
                    circle(&mut pm, x, y, r, accent, 0.30);
                    x += step;
                }
                y += step;
            }
        }
        0 => grid(&mut pm, w, h, ink, 0.16),
        1 => {
            let r = 600.0 + 40.0 * (bar as f64 * 0.9).sin() as f32;
            let cx = if bar % 2 == 0 { 0.0 } else { w };
            circle(&mut pm, cx, 0.0, r, accent, 0.95);
        }
        2 => {
            let cx = if bar % 2 == 0 { w } else { 0.0 };
            let cy = if bar % 2 == 0 { h } else { 0.0 };
            circle(&mut pm, cx, cy, 620.0, accent, 0.90);
        }
        3 => halftone(&mut pm, w, h, ink),
        4 => {
            let bw = 420.0 + 80.0 * (bar as f64 * 0.7).sin() as f32;
            if bar % 2 == 0 {
                rect(&mut pm, w - bw, 0.0, bw, h, accent, 0.95);
            } else {
                rect(&mut pm, 0.0, 0.0, bw, h, accent, 0.95);
            }
        }
        _ => {
            ring(&mut pm, if bar % 2 == 0 { 250.0 } else { w - 250.0 }, h * 0.5, 320.0, 28.0, accent, 0.8);
            let mut x = -h;
            while x < w + h {
                line(&mut pm, x, h, x + h, 0.0, 2.0, accent, 0.3);
                x += 30.0;
            }
        }
        }
    }

    // 底纹：斜纹 + 可选网点
    if ly.hatch {
        hatch(&mut pm, w, h, ink, pv(p, "hatch_alpha", 0.045), pv(p, "hatch_gap", 26.0));
    }
    if ly.halftone_wash {
        halftone_wash(&mut pm, w, h, ink, pv(p, "wash_gap", 34.0), pv(p, "wash_alpha", 0.16));
    }

    // 有歌词时中央区让位
    let lyric_shown = {
        let mut idx = -1i64;
        for (i, l) in p.lyrics.iter().enumerate() {
            if l.t <= t_raw + 1e-9 {
                idx = i as i64;
            }
        }
        idx >= 0 && !in_blank(t_raw) && t_raw < end_t(p)
    };

    // 常驻构成
    let set = persistent_set(bar);
    let (_bgc, _inkc, acc2) = (bg, ink, accent);
    for (i, e) in set.iter().enumerate() {
        if !ly.shapes {
            break;
        }
        let (fx, fy, sz0, kind, _rot) = *e;
        let mut px = fx;
        let mut py = fy;
        if lyric_shown && px > 0.2 && px < 0.8 && py > 0.24 && py < 0.76 {
            px = if px < 0.5 { 0.13 } else { 0.87 };
            py = if py < 0.5 { 0.19 } else { 0.81 };
        }
        let sz = sz0 * pv(p, "shape_scale", 0.62);
        let pk = (1.0 - ((beat_local2 - i as f32).max(0.0) / 5.0)).clamp(0.0, 1.0);
        let pw = 1.0 + 0.09 * pk;
        let rot = if bar % 2 == 0 { 22.5f32.to_radians() } else { -22.5f32.to_radians() };
        let fill = if i == 0 { acc2 } else { ink };
        let alpha = if lyric_shown { 0.86 } else { 1.0 };
        shape(&mut pm, kind, px * w, py * h, sz * pw, rot, fill, alpha, ink, 2.0);
    }

    // 小节线放射线
    if ly.rays && bar_local < 5.0 {
        let ray_n = pv(p, "ray_count", 56.0).clamp(8.0, 180.0) as i32;
        let a_bar = 0.38 * pv(p, "ray_alpha", 1.0) * (1.0 - bar_local / 5.0);
        for i in 0..ray_n {
            let a = (i as f32 / ray_n as f32) * std::f32::consts::TAU + bar as f32 * 1.7;
            let r0 = 520.0 + 40.0 * hash(i as f64 + bar as f64 * 13.0) as f32;
            let r1 = r0 + 190.0 + 250.0 * hash(i as f64 * 3.0 + bar as f64) as f32;
            line(&mut pm, w / 2.0 + a.cos() * r0, h / 2.0 + a.sin() * r0, w / 2.0 + a.cos() * r1, h / 2.0 + a.sin() * r1, 2.0, ink, a_bar);
        }
    }

    // 颗粒
    if ly.grain {
        grain(&mut pm, w, h, pv(p, "grain_strength", 1.0));
    }

    // 四角十字
    for (x, y) in [(70.0, 70.0), (w - 70.0, 70.0), (70.0, h - 70.0), (w - 70.0, h - 70.0)] {
        if !ly.crosses {
            break;
        }
        line(&mut pm, x - 16.0, y, x + 16.0, y, 1.5, ink, 0.4);
        line(&mut pm, x, y - 16.0, x, y + 16.0, 1.5, ink, 0.4);
    }

    // 抛掷（最后画，不被覆盖；开场标题期间让位，避免盖住标题）
    if ly.toss && !intro_title {
        draw_toss(&mut pm, p, frame, ink, PAPER);
    }

    // 歌词（开场标题期间先让位）
    if ly.lyrics && !intro_title {
        if lay == Lay::Bauhaus {
            draw_lyric_body(&mut pm, p, fonts, t_raw, gf, w, h, ink, bg, accent, ly.zh);
        } else {
            draw_lyric_alt(&mut pm, p, fonts, lay, t_raw, gf, w, h, ink, bg, accent, ly.zh);
        }
    }

    // 画面特效（在内容之上、四角字之下）
    if ly.sweep {
        light_sweep(&mut pm, w, h, PAPER, bar_local, pv(p, "sweep_width", 0.22), pv(p, "sweep_alpha", 0.055));
    }
    if ly.impact {
        impact_ring(&mut pm, w, h, PAPER, pulse, pv(p, "impact_radius", 620.0), pv(p, "impact_strength", 0.18));
    }
    if ly.beatflash {
        beat_flash(&mut pm, w, h, PAPER, pulse, pv(p, "beatflash_strength", 0.05));
    }
    if ly.scanlines {
        scanlines(&mut pm, w, h, INK, pv(p, "scan_gap", 3.0), pv(p, "scan_alpha", 0.055));
    }
    if ly.vignette {
        vignette(&mut pm, w, h, INK, pv(p, "vignette_strength", 0.020), pv(p, "vignette_depth", 260.0));
    }

    // 附加特效：波形 / 粒子 / 尘埃 / 故障 / 抖动 / 缩放 / 色差
    if ly.waveform {
        drawn_waveform(&mut pm, p, frame, ink, accent);
    }
    if ly.particles {
        drawn_particles(&mut pm, p, frame, ink, accent);
    }
    if ly.dust {
        drawn_dust(&mut pm, t_raw as f32, w, h, ink, pv(p, "dust_count", 36.0));
    }
    if ly.glitch {
        let env = onset_env(p, frame as f64);
        let adaptive = pv(p, "glitch_adaptive", 1.0) >= 0.5;
        let rate = if adaptive {
            pv(p, "glitch_rate", 0.32) * (0.35 + 1.7 * env)
        } else {
            pv(p, "glitch_rate", 0.32)
        };
        let amt = if adaptive {
            pv(p, "glitch_amount", 14.0) * (0.55 + 1.1 * env)
        } else {
            pv(p, "glitch_amount", 14.0)
        };
        glitch_slices(&mut pm, frame, pulse, pv(p, "glitch_bands", 5.0) as i32, amt * rs(), rate);
    }
    if ly.shake {
        let adaptive = pv(p, "shake_adaptive", 1.0) >= 0.5;
        let env = onset_env(p, frame as f64);
        let trig = if adaptive { env > 0.02 } else { pulse > 0.05 };
        if trig {
            let k = if adaptive { (0.25 * pulse + 0.95 * env).clamp(0.0, 1.4) } else { pulse };
            let amp = pv(p, "shake_strength", 10.0) * k;
            let dx = (hash(frame as f64 * 1.7) as f32 - 0.5) * 2.0 * amp;
            let dy = (hash(frame as f64 * 2.3) as f32 - 0.5) * 2.0 * amp;
            shake_pixels(
                &mut pm,
                (dx * rs()).round() as i32,
                (dy * rs()).round() as i32,
            );
        }
    }
    if ly.bokeh {
        drawn_bokeh(&mut pm, w, h, t_raw as f32, p, accent, PAPER);
    }
    if ly.tracking {
        drawn_tracking(&mut pm, w, h, bar, accent, ink, pv(p, "tracking_alpha", 1.0));
    }
    if ly.rain {
        let n = pv(p, "rain_count", 40.0) as i32;
        drawn_rain(&mut pm, w, h, t_raw as f32, ink, accent, n, pv(p, "rain_speed", 1.0));
    }
    if ly.zoom_punch {
        let adaptive = pv(p, "zoom_adaptive", 1.0) >= 0.5;
        let env = onset_env(p, frame as f64);
        let amt = if adaptive {
            pv(p, "zoom_amount", 0.012) * (0.35 + 1.9 * env)
        } else {
            pv(p, "zoom_amount", 0.012) * pulse
        };
        zoom_frame(&mut pm, 1.0 + amt);
    }
    if ly.rgb_split {
        let adaptive = pv(p, "rgb_adaptive", 1.0) >= 0.5;
        let env = onset_env(p, frame as f64);
        let (px, st) = if adaptive {
            (
                pv(p, "rgb_px", 5.0) * (0.35 + 1.9 * env),
                (pv(p, "rgb_strength", 0.85) * (0.45 + 0.95 * env)).clamp(0.0, 1.0),
            )
        } else {
            (pv(p, "rgb_px", 5.0), pv(p, "rgb_strength", 0.85))
        };
        rgb_split(&mut pm, (px * rs()).round() as i32, st);
    }

    // 四角小字 + 四角 L
    if ly.labels {
        if lay == Lay::Bauhaus {
            draw_labels(&mut pm, fonts, w, h, ink, p);
        } else {
            draw_labels_alt(&mut pm, fonts, w, h, ink, p, lay);
        }
    }
    if ly.corners {
        if lay == Lay::Bauhaus {
            draw_corners(&mut pm, w, h, ink, pulse, p);
        } else {
            draw_corners_alt(&mut pm, w, h, ink, lay);
        }
    }
    if lay != Lay::Bauhaus && ly.corners && !intro {
        draw_decor_alt(&mut pm, fonts, p, lay, w, h, accent, bar, t_raw, beat);
    }

    // 结尾压黑
    let end = end_t(p);
    if ly.endfade && t_raw > end {
        let span = (p.frames as f64 / p.fps.max(1e-6) - end).max(0.001);
        let a = ((t_raw - end) / span).clamp(0.0, 1.0) as f32;
        rect(&mut pm, 0.0, 0.0, w, h, (0, 0, 0), a);
    }

    // 上下遮幅
    if ly.letterbox {
        letterbox(&mut pm, w, h, pv(p, "letterbox_h", 0.055));
    }

    let _ = beat_frames;
    pm
}

fn paper_stroke(bg: Rgb) -> Rgb {
    bg
}

fn grid(pm: &mut Pixmap, w: f32, h: f32, c: Rgb, a: f32) {
    let step = 120.0;
    let mut x = step;
    while x < w {
        line(pm, x, 0.0, x, h, 1.5, c, a);
        x += step;
    }
    let mut y = step;
    while y < h {
        line(pm, 0.0, y, w, y, 1.5, c, a);
        y += step;
    }
}

fn halftone(pm: &mut Pixmap, w: f32, h: f32, c: Rgb) {
    let mut y = 30.0;
    while y < h {
        let mut x = 30.0;
        while x < w {
            let r = 1.0 + 6.5 * hash((x * 0.017 + y * 0.031) as f64) as f32;
            circle(pm, x, y, r, c, 0.45);
            x += 30.0;
        }
        y += 30.0;
    }
}

fn draw_corners(pm: &mut Pixmap, w: f32, h: f32, ink: Rgb, pulse: f32, p: &Project) {
    let len = 96.0;
    let t = 8.0;
    let k = 1.0 + pv(p, "corner_pulse", 0.55) * pulse;
    let (l, th) = (len * k, t * k);
    // 左上
    rect(pm, 0.0, 0.0, l, th, ink, 0.94);
    rect(pm, 0.0, 0.0, th, l, ink, 0.94);
    // 右上
    rect(pm, w - l, 0.0, l, th, ink, 0.94);
    rect(pm, w - th, 0.0, th, l, ink, 0.94);
    // 左下
    rect(pm, 0.0, h - th, l, th, ink, 0.94);
    rect(pm, 0.0, h - l, th, l, ink, 0.94);
    // 右下
    rect(pm, w - l, h - th, l, th, ink, 0.94);
    rect(pm, w - th, h - l, th, l, ink, 0.94);
}

fn onset_density(p: &Project, frame: f64, half: f64) -> f64 {
    // 抛掷节奏跟随鼓点密度：统计以该帧为中心、±half 帧内的起音个数
    if p.onsets.is_empty() {
        return 4.0;
    }
    let lo = frame - half;
    let hi = frame + half;
    let a = p.onsets.partition_point(|o| o[0] < lo);
    let b = p.onsets.partition_point(|o| o[0] <= hi);
    (b - a) as f64
}

fn onset_env(p: &Project, frame: f64) -> f32 {
    // 0..1：最近一次起音之后的衰减包络（半拍内线性衰减）
    if p.onsets.is_empty() {
        return 0.0;
    }
    let idx = p.onsets.partition_point(|o| o[0] <= frame);
    if idx == 0 {
        return 0.0;
    }
    let last = p.onsets[idx - 1];
    let half = (p.fps * 0.5).max(1.0);
    let maxs = p.onsets.iter().map(|o| o[1]).fold(0.0f64, f64::max).max(1e-6);
    let strength = (last[1] / maxs).clamp(0.15, 1.0);
    (strength * (1.0 - (frame - last[0]).max(0.0) / half)).clamp(0.0, 1.0) as f32
}

fn toss_every_halves(p: &Project, frame: f64) -> i64 {
    // 抛掷节奏跟随鼓点密度：半拍为最小网格，密度越高隔得越少 -> 投得越快
    if pv(p, "toss_adaptive", 1.0) < 0.5 {
        return 4; // 固定 2 拍
    }
    let d = onset_density(p, frame, p.fps * 0.5).max(2.0);
    if d >= 4.5 {
        2 // 约 1 拍一个（~2.1 次/秒）
    } else if d <= 2.6 {
        8 // 约 4 拍一个，稀疏段更悠
    } else {
        4 // 约 2 拍一个
    }
}

fn toss_place(pm: &mut Pixmap, p: &Project, idx: f64, u: f32, ink: Rgb, pap: Rgb, gb: f32) {
    let w = p.width as f32;
    let h = p.height as f32;
    let seed = idx * 7.31;
    let y0 = h + 180.0;
    let apex = h * (0.52 + 0.20 * hash(seed * 2.7) as f32);
    let rise = y0 - apex;
    let y = y0 - 4.0 * rise * u * (1.0 - u);
    let x0 = w * (0.12 + 0.76 * hash(seed * 3.1) as f32);
    let x = x0 + (hash(seed * 4.7) as f32 - 0.5) * 260.0 * u;
    let spin = std::f32::consts::TAU * (hash(seed * 5.9) as f32 * 0.8 + u * 0.8);
    let kind = idx.rem_euclid(4.0) as usize;
    let sc = 0.9 + 0.2 * (std::f32::consts::PI * u).sin();
    let size = match kind {
        0 => 68.0,
        1 => 72.0,
        2 => 76.0,
        _ => 72.0,
    } * sc * pv(p, "toss_size", 1.0);
    shape(pm, kind, x, y, size, spin, ink, 1.0, pap, 6.0);
    // 拖影：同一抛掷物的前两帧位置淡淡叠一层
    if p.layers.ghost {
        let ga = pv(p, "ghost_alpha", 0.18) * gb;
        for gi in 1..=2 {
            let uu = u - 0.11 * gi as f32;
            if uu <= 0.0 {
                continue;
            }
            let yy = y0 - 4.0 * rise * uu * (1.0 - uu);
            let xx = x0 + (hash(seed * 4.7) as f32 - 0.5) * 260.0 * uu;
            let sp = std::f32::consts::TAU * (hash(seed * 5.9) as f32 * 0.8 + uu * 0.8);
            shape(pm, kind, xx, yy, size * 0.92, sp, ink, ga / gi as f32, pap, 0.0);
        }
    }
}

fn draw_toss(pm: &mut Pixmap, p: &Project, frame: u32, ink: Rgb, pap: Rgb) {
    let per = period(p);
    let beat_frames = per * p.fps;
    let beat0 = (p.phase * p.fps).round();
    let rel = frame as f64 - beat0;
    if rel < 0.0 {
        return;
    }
    let gb = if pv(p, "ghost_adaptive", 1.0) >= 0.5 {
        0.35 + 1.5 * onset_env(p, frame as f64)
    } else {
        1.0
    };
    // 自适应：每个鼓点（起音）投一个，频率与鼓点一致；生命期约 1 拍，允许少量重叠
    if pv(p, "toss_adaptive", 1.0) >= 0.5 && !p.onsets.is_empty() {
        let t = frame as f64;
        let life = beat_frames.max(4.0);
        let b = p.onsets.partition_point(|o| o[0] <= t);
        let lo = b.saturating_sub(4);
        for j in lo..b {
            let start = p.onsets[j][0];
            let local = t - start;
            if local < 0.0 || local >= life {
                continue;
            }
            let u = (local / life).clamp(0.0, 1.0) as f32;
            if std::env::var("BEATSYNC_DEBUG_TOSS").ok().as_deref() == Some("1") {
                eprintln!("toss frame={} onset={} u={:.2} life={:.1}", frame, j, u, life);
            }
            toss_place(pm, p, j as f64, u, ink, pap, gb);
        }
        return;
    }
    // 兜底：没有起音表或关闭自适应时，固定 2 拍一个（旧版行为）
    let every: i64 = 4;
    let half = beat_frames * 0.5;
    let imax = (rel / half).floor() as i64;
    for i in (imax - 8).max(0)..=imax {
        if i % every != 0 {
            continue;
        }
        let start = i as f64 * half;
        let dur = every as f64 * half;
        let local = rel - start;
        if local < 0.0 || local >= dur {
            continue;
        }
        let u = (local / dur).clamp(0.0, 1.0) as f32;
        if std::env::var("BEATSYNC_DEBUG_TOSS").ok().as_deref() == Some("1") {
            eprintln!("toss frame={} i={} every={} u={:.2}", frame, i, every, u);
        }
        toss_place(pm, p, i as f64, u, ink, pap, gb);
    }
}

fn grain_static() -> &'static Pixmap {
    static CELL: OnceLock<Pixmap> = OnceLock::new();
    CELL.get_or_init(|| {
        let mut pm = Pixmap::new(256, 256).unwrap();
        for y in 0..256u32 {
            for x in 0..256u32 {
                let i = (y * 256 + x) as usize;
                let v = (190.0 + hash(i as f64 * 0.37) * 62.0) as u8;
                let idx = i * 4;
                let d = pm.data_mut();
                // tiny-skia 的 Pixmap 数据是**预乘 alpha**的，直接写未乘颜色会产生非法像素
                let pv = ((v as u16 * 44 + 127) / 255) as u8;
                d[idx] = pv;
                d[idx + 1] = pv;
                d[idx + 2] = pv;
                d[idx + 3] = 44;
            }
        }
        pm
    })
}

fn grain(pm: &mut Pixmap, w: f32, h: f32, strength: f32) {
    let g = grain_static();
    let pat = Pattern::new(g.as_ref(), SpreadMode::Repeat, FilterQuality::Nearest, 1.0, Transform::identity());
    let mut paint = Paint::default();
    paint.shader = pat.into();
    paint.blend_mode = BlendMode::Multiply;
    if let Some(r) = tiny_skia::Rect::from_xywh(0.0, 0.0, w, h) {
        let reps = strength.clamp(0.0, 3.0);
        if reps <= 0.01 {
            return;
        }
        let passes = (reps.floor() as i32).max(1) + if reps.fract() > 0.5 { 1 } else { 0 };
        let _ = (&r, &paint);
        // 逐行并行做 Multiply 混合：目标不透明，Multiply 简化为
        // out = dst*(255-sa)/255 + src*dst/255（src 为预乘值）。
        let tw = g.width() as usize;
        let row = pm.width() as usize * 4;
        let gd = g.data();
        for _ in 0..passes {
            let data = pm.data_mut();
            par_rows(data, row, |y, drow| {
                let ty = (y % 256) * tw * 4;
                for x in 0..(drow.len() / 4) {
                    let si = ty + (x % 256) * 4;
                    let sa = gd[si + 3] as u32;
                    let inv = 255 - sa;
                    for c in 0..3 {
                        let d = drow[x * 4 + c] as u32;
                        let sc = gd[si + c] as u32;
                        let v = (d * inv + sc * d + 127) / 255;
                        drow[x * 4 + c] = v.min(255) as u8;
                    }
                }
            });
        }
    }
}

fn downscale(src: &Pixmap, k: u32) -> Pixmap {
    let w = src.width() / k;
    let h = src.height() / k;
    let mut out = Pixmap::new(w, h).expect("downscale pixmap");
    let sw = src.width() as usize;
    for y in 0..h {
        for x in 0..w {
            let (mut r, mut g, mut b) = (0u32, 0u32, 0u32);
            for dy in 0..k {
                for dx in 0..k {
                    let sx = x * k + dx;
                    let sy = y * k + dy;
                    let i = ((sy as usize) * sw + sx as usize) * 4;
                    let d = src.data();
                    r += d[i] as u32;
                    g += d[i + 1] as u32;
                    b += d[i + 2] as u32;
                }
            }
            let n = (k * k) as u32;
            let o = ((y as usize) * w as usize + x as usize) * 4;
            let d = out.data_mut();
            d[o] = (r / n) as u8;
            d[o + 1] = (g / n) as u8;
            d[o + 2] = (b / n) as u8;
            d[o + 3] = 255;
        }
    }
    out
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let mut project_path: Option<String> = None;
    let mut frame: Option<u32> = None;
    let mut png: Option<String> = None;
    let mut start: Option<u32> = None;
    let mut end: Option<u32> = None;
    let mut scale: u32 = 1;
    let mut preset: String = "veryfast".to_string();
    // zerolatency：关掉 B 帧/lookahead，管道式逐帧渲染延迟最低
    let mut tune: Option<String> = Some("zerolatency".to_string());
    let mut enc_threads: Option<u32> = None;
    let mut crf_opt: Option<u32> = None;
    let mut format: String = "mp4".to_string();
    let mut codec: String = "h264".to_string();
    let mut jobs: u32 = std::thread::available_parallelism()
        .map(|n| (n.get() as u32).saturating_sub(2).clamp(1, 6))
        .unwrap_or(2);
    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "render" => {}
            "--project" => {
                i += 1;
                project_path = args.get(i).cloned();
            }
            "--frame" => {
                i += 1;
                frame = args.get(i).and_then(|s| s.parse().ok());
            }
            "--png" => {
                i += 1;
                png = args.get(i).cloned();
            }
            "--start" => {
                i += 1;
                start = args.get(i).and_then(|s| s.parse().ok());
            }
            "--end" => {
                i += 1;
                end = args.get(i).and_then(|s| s.parse().ok());
            }
            "--jobs" => {
                i += 1;
                jobs = args.get(i).and_then(|s| s.parse().ok()).unwrap_or(jobs);
            }
            "--tune" => {
                i += 1;
                tune = args.get(i).cloned().filter(|v| !v.is_empty());
            }
            "--crf" => {
                i += 1;
                crf_opt = Some(args.get(i).and_then(|s| s.parse().ok()).unwrap_or(21).clamp(0, 51));
            }
            "--format" => {
                i += 1;
                format = args.get(i).cloned().unwrap_or_else(|| "mp4".to_string()).to_lowercase();
            }
            "--codec" => {
                i += 1;
                codec = args.get(i).cloned().unwrap_or_else(|| "h264".to_string()).to_lowercase();
            }
            "--enc-threads" => {
                i += 1;
                enc_threads = args.get(i).and_then(|s| s.parse().ok());
            }
            "--preset" => {
                i += 1;
                preset = args
                    .get(i)
                    .cloned()
                    .unwrap_or_else(|| "medium".to_string());
            }
            "--scale" => {
                i += 1;
                scale = args.get(i).and_then(|s| s.parse().ok()).unwrap_or(1).max(1);
            }
            "--render-scale" => {
                i += 1;
                let v: f32 = args.get(i).and_then(|s| s.parse().ok()).unwrap_or(1.0);
                let v = v.clamp(0.1, 4.0);
                RSCALE.store((v * 1000.0).round() as u32, std::sync::atomic::Ordering::Relaxed);
            }
            _ => {}
        }
        i += 1;
    }
    let project_path = match project_path {
        Some(p) => p,
        None => {
            eprintln!("用法: beatsync-core render --project p.json [--start A --end B] [--frame N --png out.png]");
            std::process::exit(2);
        }
    };
    let raw = match fs::read_to_string(&project_path) {
        Ok(s) => s,
        Err(e) => {
            eprintln!("读不到 project.json: {e}");
            std::process::exit(2);
        }
    };
    let p: Project = match serde_json::from_str(&raw) {
        Ok(p) => p,
        Err(e) => {
            eprintln!("project.json 解析失败: {e}");
            std::process::exit(2);
        }
    };
    let fonts = Fonts::load(&p);

    // 常驻预览：stdin 一行一个帧号，stdout 回 "宽 高\n" + RGBA 原始像素。
    if args.iter().any(|a| a == "serve") {
        use std::io::{BufRead, Write};
        let stdin = std::io::stdin();
        let mut out = std::io::stdout();
        for line in stdin.lock().lines() {
            let line = match line {
                Ok(l) => l,
                Err(_) => break,
            };
            let t = line.trim();
            if t.is_empty() {
                continue;
            }
            if t == "quit" {
                break;
            }
            let f: u32 = match t.parse() {
                Ok(v) => v,
                Err(_) => continue,
            };
            let pm = render_frame(&p, f, &fonts);
            let pm = if scale > 1 { downscale(&pm, scale) } else { pm };
            let head = format!("{} {}\n", pm.width(), pm.height());
            if out.write_all(head.as_bytes()).is_err() {
                break;
            }
            if out.write_all(pm.data()).is_err() {
                break;
            }
            let _ = out.flush();
        }
        return;
    }

    if let Some(path) = png {
        let f = frame.unwrap_or(0);
        let pm = render_frame(&p, f, &fonts);
        let pm = if scale > 1 { downscale(&pm, scale) } else { pm };
        match pm.encode_png() {
            Ok(bytes) => {
                let _ = fs::write(&path, bytes);
                eprintln!("PNG {}", path);
            }
            Err(e) => eprintln!("PNG 编码失败: {e}"),
        }
        return;
    }

    if format == "frames" {
        let dir = std::path::PathBuf::from(&p.out);
        if let Err(e) = fs::create_dir_all(&dir) {
            eprintln!("建不了帧目录 {}: {e}", dir.display());
            std::process::exit(2);
        }
        let a = start.unwrap_or(0);
        let b = end.unwrap_or(p.frames).min(p.frames);
        let total = b.saturating_sub(a).max(1);
        let t0 = std::time::Instant::now();
        for f in a..b {
            let pm = render_frame(&p, f, &fonts);
            let path = dir.join(format!("frame_{:05}.png", f));
            match pm.encode_png() {
                Ok(bytes) => {
                    if fs::write(&path, bytes).is_err() {
                        eprintln!("写帧失败 {}", path.display());
                        std::process::exit(1);
                    }
                }
                Err(e) => {
                    eprintln!("PNG 编码失败: {e}");
                    std::process::exit(1);
                }
            }
            let done = f - a + 1;
            if done % 30 == 0 || done == total {
                eprintln!("FRAME {} {} {:.0}", done, total, t0.elapsed().as_secs_f64());
            }
        }
        eprintln!("DONE {}", dir.display());
        return;
    }

    let first = start.unwrap_or(0);
    let last = end.unwrap_or(p.frames).min(p.frames);
    let total = last.saturating_sub(first);

    let is_gif = format == "gif";
    let hevc = matches!(codec.as_str(), "hevc" | "h265" | "x265");
    let crf_v = crf_opt.unwrap_or(if hevc { 26 } else { 21 });
    let vcodec = if hevc { "libx265" } else { "libx264" };
    let has_audio = !is_gif && !p.audio.trim().is_empty();
    let mut ff_a: Vec<String> = vec![
        "-y".into(), "-loglevel".into(), "error".into(),
        "-f".into(), "rawvideo".into(), "-pix_fmt".into(), "rgba".into(),
        "-s".into(), format!("{}x{}", p.width, p.height),
        "-r".into(), format!("{}", p.fps),
        "-i".into(), "pipe:0".into(),
    ];
    if is_gif {
        ff_a.extend([
            "-vf".into(), "fps=15,split[s0][s1];[s0]palettegen=max_colors=192[p];[s1][p]paletteuse=dither=bayer".into(),
            "-loop".into(), "0".into(),
            p.out.clone(),
        ]);
    } else {
        if has_audio {
            ff_a.extend(["-i".into(), p.audio.clone()]);
        }
        ff_a.extend([
            "-c:v".into(), vcodec.into(),
            "-crf".into(), crf_v.to_string(),
            "-preset".into(), preset.clone(),
        ]);
        if let Some(t) = &tune {
            ff_a.push("-tune".into());
            ff_a.push(t.clone());
        }
        if let Some(n) = enc_threads {
            ff_a.push("-threads".into());
            ff_a.push(n.to_string());
        }
        if hevc {
            ff_a.extend(["-tag:v".into(), "hvc1".into()]);
        }
        ff_a.push("-pix_fmt".into());
        ff_a.push("yuv420p".into());
        if has_audio {
            ff_a.extend(["-c:a".into(), "aac".into(), "-b:a".into(), "320k".into(), "-shortest".into()]);
        }
        ff_a.push("-movflags".into());
        ff_a.push("+faststart".into());
        ff_a.push(p.out.clone());
    }
    let ff = Command::new("ffmpeg")
        .args(&ff_a)
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::inherit())
        .spawn();

    let mut child = match ff {
        Ok(c) => c,
        Err(e) => {
            eprintln!("调不起 ffmpeg: {e}");
            std::process::exit(2);
        }
    };
    let mut stdin = child.stdin.take().expect("stdin");

    let t0 = std::time::Instant::now();
    let profile = std::env::var("BEATSYNC_PROFILE").is_ok();
    let njobs = jobs.clamp(1, 16) as usize;
    let mut t_render = 0f64;
    let mut t_write = 0f64;
    let mut write_failed = false;

    if njobs <= 1 {
        for f in first..last {
            let tr = std::time::Instant::now();
            let pm = render_frame(&p, f, &fonts);
            if profile {
                t_render += tr.elapsed().as_secs_f64();
            }
            let tw = std::time::Instant::now();
            if let Err(e) = stdin.write_all(pm.data()) {
                eprintln!("写 ffmpeg 失败: {e}");
                write_failed = true;
                break;
            }
            if profile {
                t_write += tw.elapsed().as_secs_f64();
            }
            if f % 30 == 0 || f + 1 == last {
                eprintln!("FRAME {} {} {:.0}", f + 1, total, t0.elapsed().as_secs_f64());
            }
        }
    } else {
        use std::collections::BTreeMap;
        use std::sync::mpsc::sync_channel;
        let (tx, rx) = sync_channel::<(u32, Pixmap)>(njobs * 2);
        std::thread::scope(|scope| {
            for j in 0..njobs {
                let tx = tx.clone();
                let fonts = &fonts;
                let proj = &p;
                scope.spawn(move || {
                    let mut f = first + j as u32;
                    while f < last {
                        let pm = render_frame(proj, f, fonts);
                        if tx.send((f, pm)).is_err() {
                            break;
                        }
                        f += njobs as u32;
                    }
                });
            }
            drop(tx);
            let mut buf: BTreeMap<u32, Pixmap> = BTreeMap::new();
            let mut next = first;
            for (f, pm) in rx {
                buf.insert(f, pm);
                while let Some(fr) = buf.remove(&next) {
                    let tw = std::time::Instant::now();
                    if let Err(e) = stdin.write_all(fr.data()) {
                        eprintln!("写 ffmpeg 失败: {e}");
                        write_failed = true;
                        return;
                    }
                    if profile {
                        t_write += tw.elapsed().as_secs_f64();
                    }
                    next += 1;
                    if next % 30 == 0 || next == last {
                        eprintln!("FRAME {} {} {:.0}", next, total, t0.elapsed().as_secs_f64());
                    }
                }
            }
        });
    }

    if profile {
        let n = (last - first).max(1) as f64;
        if njobs <= 1 {
            eprintln!(
                "PROFILE(single) frames={:.0} render_ms={:.1} write_ms={:.1}",
                n,
                t_render * 1000.0 / n,
                t_write * 1000.0 / n
            );
        } else {
            let wall = t0.elapsed().as_secs_f64();
            eprintln!(
                "PROFILE(parallel jobs={}) frames={:.0} wall_ms={:.1} write_ms={:.1}",
                njobs,
                n,
                wall * 1000.0 / n,
                t_write * 1000.0 / n
            );
        }
    }
    drop(stdin);
    match child.wait() {
        Ok(s) => {
            if s.success() {
                eprintln!("DONE {}", p.out);
            } else {
                eprintln!("ffmpeg 退出码 {:?}", s.code());
                std::process::exit(1);
            }
        }
        Err(e) => {
            eprintln!("等待 ffmpeg 失败: {e}");
            std::process::exit(1);
        }
    }
}


/// 光斑：缓慢漂移的半透明圆，柔和背景
fn drawn_bokeh(pm: &mut Pixmap, w: f32, h: f32, t: f32, p: &Project, accent: Rgb, paper: Rgb) {
    let n = pv(p, "bokeh_count", 12.0).clamp(1.0, 48.0) as i32;
    let a = pv(p, "bokeh_alpha", 1.0).clamp(0.0, 3.0);
    for i in 0..n {
        let s = i as f64 * 13.7;
        let x = (hash(s * 1.7) as f32 + 0.04 * (t * 0.13 + i as f32).sin()) * w;
        let y = (hash(s * 2.3) as f32 + 0.03 * (t * 0.11 + i as f32).cos()) * h;
        let r = (16.0 + 66.0 * hash(s * 3.1) as f32) * rs();
        let c = if i % 3 == 0 { accent } else { paper };
        circle(pm, x, y, r, c, 0.05 * a);
        circle(pm, x, y, r * 0.62, c, 0.06 * a);
    }
}

/// 磁带条纹：横向半透明条，随小节漂移
fn drawn_tracking(pm: &mut Pixmap, w: f32, h: f32, bar: i64, accent: Rgb, ink: Rgb, alpha: f32) {
    let a = alpha.clamp(0.0, 3.0);
    let n = 2 + bar.rem_euclid(4);
    for i in 0..n {
        let sy = hash(bar as f64 * 7.1 + i as f64 * 3.7) as f32;
        let y = sy * h;
        let bh = (3.0 + 18.0 * hash(bar as f64 * 9.3 + i as f64) as f32) * rs();
        let c = if i % 2 == 0 { accent } else { ink };
        rect(pm, 0.0, y, w, bh, c, 0.08 * a);
    }
}

/// 雨丝：竖向细线循环下落，鼓点附近更亮
fn drawn_rain(pm: &mut Pixmap, w: f32, h: f32, t: f32, ink: Rgb, accent: Rgb, count: i32, speed: f32) {
    let n = count.clamp(4, 160);
    let sp = speed.clamp(0.1, 4.0);
    for i in 0..n {
        let s = i as f64 * 9.31;
        let x = hash(s) as f32 * w;
        let len = (36.0 + 130.0 * hash(s * 2.1) as f32) * rs();
        let v = (260.0 + 420.0 * hash(s * 3.3) as f32) * sp;
        let y = ((t * v + hash(s * 4.1) as f32 * h * 2.0) % (h + len * 2.0)) - len;
        let a = 0.05 + 0.09 * hash(s * 5.3) as f32;
        let c = if i % 5 == 0 { accent } else { ink };
        line(pm, x, y, x - 7.0, y + len, 1.5, c, a);
    }
}
