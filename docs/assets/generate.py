"""Generates the README images: hero banner and flow diagram (TR/EN), terminal demo.

Usage: python docs/assets/generate.py docs/assets
The terminal demo mirrors kapsul's real output format; update it when that format changes."""
import random
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace"
EVREN, EVREN_D = "#6E56CF", "#9D8CF5"
CLAUDE = "#D97757"


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ------------------------------------------------------------------ hero banner
def hero(lang):
    t = {
        "tr": ("Rutin kodlama işlerini Evren'deki modellere yaptırın,",
               "Claude'a yalnızca kontrol ettirin. Hepsi yalıtılmış bir sandıkta.",
               "resmî değildir · MIT"),
        "en": ("Have Evren's models do the routine coding work,",
               "let Claude only review it. All inside an isolated sandbox.",
               "unofficial · MIT"),
    }[lang]
    rnd = random.Random(7)
    stars = []
    for i in range(70):
        x, y = rnd.uniform(0, 880), rnd.uniform(0, 240)
        if 40 < x < 330 and 40 < y < 200:      # keep the capsule area calm
            continue
        r = rnd.choice([0.6, 0.8, 1.0, 1.3])
        d = rnd.uniform(0, 4)
        cls = "tw" if i % 3 == 0 else ""
        stars.append(f'<circle class="{cls}" cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="#fff" '
                     f'opacity="{rnd.uniform(.35, .9):.2f}" style="animation-delay:{d:.1f}s"/>')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 240" width="880" height="240" role="img" aria-label="kapsul">
  <title>kapsul</title>
  <defs>
    <linearGradient id="sky" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#0B1026"/><stop offset=".6" stop-color="#1A1446"/><stop offset="1" stop-color="#2A1535"/>
    </linearGradient>
    <radialGradient id="glow" cx=".5" cy=".5" r=".5">
      <stop offset="0" stop-color="{EVREN_D}" stop-opacity=".45"/><stop offset="1" stop-color="{EVREN_D}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="left" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#A897FF"/><stop offset="1" stop-color="{EVREN}"/>
    </linearGradient>
    <linearGradient id="right" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#F0A283"/><stop offset="1" stop-color="{CLAUDE}"/>
    </linearGradient>
    <clipPath id="pill"><rect x="-90" y="-34" width="180" height="68" rx="34"/></clipPath>
  </defs>
  <style>
    .tw {{ animation: tw 4s ease-in-out infinite; }}
    @keyframes tw {{ 0%,100% {{ opacity:.2 }} 50% {{ opacity:1 }} }}
    .float {{ animation: fl 6s ease-in-out infinite; transform-box: fill-box; }}
    @keyframes fl {{ 0%,100% {{ transform: translateY(0) }} 50% {{ transform: translateY(-6px) }} }}
    @media (prefers-reduced-motion: reduce) {{ .tw, .float {{ animation: none }} }}
  </style>
  <rect width="880" height="240" rx="16" fill="url(#sky)"/>
  {''.join(stars)}
  <circle cx="185" cy="120" r="120" fill="url(#glow)"/>
  <g class="float">
    <g transform="translate(185 120) rotate(-24)">
      <g clip-path="url(#pill)">
        <rect x="-90" y="-34" width="90" height="68" fill="url(#left)"/>
        <rect x="0" y="-34" width="90" height="68" fill="url(#right)"/>
        <rect x="-90" y="-34" width="180" height="22" fill="#fff" opacity=".16"/>
      </g>
      <rect x="-90" y="-34" width="180" height="68" rx="34" fill="none" stroke="#fff" stroke-opacity=".35" stroke-width="1.5"/>
      <line x1="0" y1="-34" x2="0" y2="34" stroke="#fff" stroke-opacity=".45" stroke-width="1.5"/>
    </g>
  </g>
  <text x="350" y="104" font-family="{SANS}" font-size="56" font-weight="700" fill="#fff" letter-spacing="-1">kapsul</text>
  <text x="352" y="142" font-family="{SANS}" font-size="17" fill="#E6E1FF">{esc(t[0])}</text>
  <text x="352" y="166" font-family="{SANS}" font-size="17" fill="#E6E1FF">{esc(t[1])}</text>
  <g font-family="{SANS}" font-size="12.5" font-weight="600">
    <rect x="352" y="186" width="72" height="24" rx="12" fill="{EVREN}" fill-opacity=".35" stroke="{EVREN_D}" stroke-opacity=".7"/>
    <text x="388" y="202" text-anchor="middle" fill="#fff">Evren</text>
    <text x="436" y="202" fill="#B9B2D9">→</text>
    <rect x="452" y="186" width="80" height="24" rx="12" fill="{CLAUDE}" fill-opacity=".30" stroke="{CLAUDE}" stroke-opacity=".8"/>
    <text x="492" y="202" text-anchor="middle" fill="#fff">Claude</text>
    <text x="548" y="202" font-weight="400" fill="#9F98C4">{esc(t[2])}</text>
  </g>
</svg>
'''


# ------------------------------------------------------------------ flow diagram
def flow(lang):
    L = {
        "tr": dict(issues="50 issue", issues2="GitHub · tasks.md", rules="Etiket kuralları",
                   sandbox="sandık", net="ağ: yalnızca Evren · .env gizli", test="test ✓",
                   pkg="İnceleme paketi", p1="görev", p2="ajan raporu", p3="test sonucu", p4="diff",
                   claude="Claude", claude2="inceler", pr="taslak PR", reject="geri bildirimle bir tur daha",
                   bypass="security / architecture → Claude kendisi yapar", retry="test geçmezse hata çıktısıyla tekrar"),
        "en": dict(issues="50 issues", issues2="GitHub · tasks.md", rules="Label rules",
                   sandbox="sandbox", net="network: Evren only · .env hidden", test="test ✓",
                   pkg="Review package", p1="task", p2="agent report", p3="test result", p4="diff",
                   claude="Claude", claude2="reviews", pr="draft PR", reject="one more round with feedback",
                   bypass="security / architecture → Claude does it itself", retry="failing test → retry with the output"),
    }[lang]
    jobs = [("#7", "deepseek"), ("#9", "glm"), ("#12", "deepseek")]
    job_svg = []
    for i, (n, m) in enumerate(jobs):
        y = 150 + i * 46
        job_svg.append(f'''
    <g class="job" style="animation-delay:{i * .6:.1f}s">
      <rect x="416" y="{y}" width="198" height="34" rx="17" class="card"/>
      <circle cx="434" cy="{y + 17}" r="6" fill="{EVREN}"/>
      <text x="447" y="{y + 22}" class="mono">{n}  {m}</text>
      <rect x="548" y="{y + 7}" width="56" height="20" rx="10" class="ok"/>
      <text x="576" y="{y + 21}" text-anchor="middle" class="oktext">{esc(L["test"])}</text>
    </g>''')
    chips = [("bug → deepseek", EVREN), ("feature → glm", EVREN), ("security → Claude", CLAUDE)]
    chip_svg = []
    for i, (txt, col) in enumerate(chips):
        y = 162 + i * 40
        chip_svg.append(f'<rect x="200" y="{y}" width="150" height="28" rx="14" fill="{col}" fill-opacity=".14" stroke="{col}" stroke-opacity=".7"/>'
                        f'<text x="275" y="{y + 19}" text-anchor="middle" class="mono small">{esc(txt)}</text>')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 432" width="960" height="432" role="img" aria-label="kapsul flow">
  <title>kapsul: {esc(L["issues"])} → {esc(L["rules"])} → Evren ({esc(L["sandbox"])}) → {esc(L["pkg"])} → Claude → {esc(L["pr"])}</title>
  <defs>
    <marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0 0 L10 5 L0 10 z" class="ahead"/>
    </marker>
    <marker id="ahc" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0 0 L10 5 L0 10 z" fill="{CLAUDE}"/>
    </marker>
  </defs>
  <style>
    text {{ font-family: {SANS}; fill: #1F2328; font-size: 14px; }}
    .mono {{ font-family: {MONO}; font-size: 12.5px; }}
    .small {{ font-size: 12px; }}
    .muted {{ fill: #59636E; font-size: 12px; }}
    .title {{ font-weight: 600; font-size: 14.5px; }}
    .card {{ fill: #F6F8FA; stroke: #D0D7DE; }}
    .box {{ fill: #FFFFFF; stroke: #D0D7DE; }}
    .ok {{ fill: #1A7F37; fill-opacity: .12; stroke: #1A7F37; stroke-opacity: .6; }}
    .oktext {{ fill: #1A7F37; font-size: 11.5px; font-weight: 600; }}
    .line {{ fill: none; stroke: #8C959F; stroke-width: 2; }}
    .ahead {{ fill: #8C959F; }}
    .capsule {{ fill: {EVREN}; fill-opacity: .06; stroke: {EVREN}; stroke-width: 2; stroke-dasharray: 7 6; }}
    .flow {{ stroke-dasharray: 6 7; animation: march 1.2s linear infinite; }}
    .cflow {{ fill: none; stroke: {CLAUDE}; stroke-width: 2; stroke-dasharray: 6 7; animation: march 1.2s linear infinite; }}
    @keyframes march {{ to {{ stroke-dashoffset: -26 }} }}
    .job {{ animation: pulse 3.6s ease-in-out infinite; }}
    @keyframes pulse {{ 0%,100% {{ opacity: 1 }} 50% {{ opacity: .72 }} }}
    .spin {{ animation: spin 24s linear infinite; transform-origin: 882px 196px; }}
    @keyframes spin {{ to {{ transform: rotate(360deg) }} }}
    @media (prefers-color-scheme: dark) {{
      text {{ fill: #E6EDF3; }}
      .muted {{ fill: #9198A1; }}
      .card {{ fill: #161B22; stroke: #30363D; }}
      .box {{ fill: #0D1117; stroke: #30363D; }}
      .ok {{ fill: #3FB950; stroke: #3FB950; fill-opacity: .14; }}
      .oktext {{ fill: #3FB950; }}
      .line {{ stroke: #6E7681; }}
      .ahead {{ fill: #6E7681; }}
      .capsule {{ stroke: {EVREN_D}; fill: {EVREN_D}; fill-opacity: .07; }}
    }}
    @media (prefers-reduced-motion: reduce) {{ .flow, .cflow, .job, .spin {{ animation: none }} }}
  </style>

  <!-- bypass: tasks routed to Claude -->
  <path d="M275 150 C275 60, 420 52, 600 52 S 882 70, 882 150" class="cflow" marker-end="url(#ahc)"/>
  <text x="600" y="42" text-anchor="middle" class="muted">{esc(L["bypass"])}</text>

  <!-- 1 issues -->
  <rect x="34" y="166" width="118" height="92" rx="10" class="card"/>
  <rect x="27" y="173" width="118" height="92" rx="10" class="card"/>
  <rect x="20" y="180" width="118" height="92" rx="10" class="box"/>
  <text x="79" y="220" text-anchor="middle" class="title">{esc(L["issues"])}</text>
  <text x="79" y="242" text-anchor="middle" class="muted">{esc(L["issues2"])}</text>
  <path d="M146 226 L186 226" class="line flow" marker-end="url(#ah)"/>

  <!-- 2 routing -->
  <rect x="190" y="118" width="170" height="210" rx="12" class="box"/>
  <text x="275" y="146" text-anchor="middle" class="title">{esc(L["rules"])}</text>
  {''.join(chip_svg)}
  <text x="275" y="300" text-anchor="middle" class="muted">p0 › p1 › p2 …</text>
  <path d="M360 223 L398 223" class="line flow" marker-end="url(#ah)"/>

  <!-- 3 sandbox capsule -->
  <rect x="402" y="96" width="226" height="254" rx="34" class="capsule"/>
  <g transform="translate(424 116)">
    <rect x="0" y="6" width="14" height="11" rx="2" fill="{EVREN}"/>
    <path d="M3 6 V3 a4 4 0 0 1 8 0 V6" fill="none" stroke="{EVREN}" stroke-width="2"/>
  </g>
  <text x="446" y="129" class="title">Evren · {esc(L["sandbox"])}</text>
  {''.join(job_svg)}
  <text x="515" y="306" text-anchor="middle" class="muted">{esc(L["net"])}</text>
  <text x="515" y="326" text-anchor="middle" class="muted">{esc(L["retry"])}</text>
  <path d="M628 223 L662 223" class="line flow" marker-end="url(#ah)"/>

  <!-- 4 review package -->
  <rect x="666" y="140" width="132" height="166" rx="10" class="box"/>
  <text x="732" y="166" text-anchor="middle" class="title">{esc(L["pkg"])}</text>
  <g class="mono small">
    <text x="682" y="194">· {esc(L["p1"])}</text>
    <text x="682" y="218">· {esc(L["p2"])}</text>
    <text x="682" y="242">· {esc(L["p3"])}</text>
    <text x="682" y="266">· {esc(L["p4"])}</text>
  </g>
  <path d="M798 210 L838 202" class="line flow" marker-end="url(#ah)"/>

  <!-- 5 Claude -->
  <circle cx="882" cy="196" r="40" fill="{CLAUDE}" fill-opacity=".14" stroke="{CLAUDE}" stroke-width="2"/>
  <g class="spin" fill="{CLAUDE}">
    <path d="M882 172 L885 192 L905 196 L885 200 L882 220 L879 200 L859 196 L879 192 Z"/>
  </g>
  <text x="882" y="258" text-anchor="middle" class="title">{esc(L["claude"])}</text>
  <text x="882" y="276" text-anchor="middle" class="muted">{esc(L["claude2"])}</text>

  <!-- 6 draft PR -->
  <path d="M882 284 L882 318" class="line flow" marker-end="url(#ah)"/>
  <rect x="832" y="322" width="100" height="34" rx="17" class="ok"/>
  <text x="882" y="344" text-anchor="middle" class="oktext" style="font-size:13px">{esc(L["pr"])}</text>

  <!-- reject loop back into the sandbox -->
  <path d="M850 222 C 820 300, 780 392, 640 392 L 560 392 C 530 392, 515 380, 515 354" class="cflow" marker-end="url(#ahc)"/>
  <text x="690" y="412" text-anchor="middle" class="muted">reject -m · {esc(L["reject"])}</text>
</svg>
'''


# ------------------------------------------------------------------ terminal demo
def terminal():
    P = "#8B949E"
    lines = [
        ("$ ", "kapsul tasks github --label kapsul", "cmd"),
        ("", "id     prio  model                 status  title", "head"),
        ("", "gh-7   p1    deepseek-v4.1-flash   -       Empty password returns a 500", "out"),
        ("", "gh-12  p1    claude                -       Move session storage to Redis", "out"),
        ("", "gh-9   p2    deepseek-v4.1-flash   -       Add CSV export to the report page", "out"),
        ("", "2 to Evren, 1 for Claude. Run: kapsul queue github", "dim"),
        ("$ ", "kapsul queue github --label kapsul", "cmd"),
        ("", "[gh-12] routed to Claude: Move session storage to Redis", "claude"),
        ("", "kapsul: delegating 2 task(s), 2 at a time", "dim"),
        ("", "[gh-7] attempt 1 with deepseek-v4.1-flash ...", "out"),
        ("", "[gh-9] attempt 1 with deepseek-v4.1-flash ...", "out"),
        ("", "[gh-7] ready for review (1 commit(s), check: make test)", "ok"),
        ("", "[gh-9] attempt 2 with deepseek-v4.1-flash ...", "warn"),
        ("", "[gh-9] ready for review (2 commit(s), check: make test)", "ok"),
        ("$ ", "kapsul review approve gh-7", "cmd"),
        ("", "kapsul: gh-7 approved: draft PR https://github.com/you/app/pull/31", "ok"),
    ]
    colors = {"cmd": "#E6EDF3", "head": "#8B949E", "out": "#C9D1D9", "dim": P, "claude": "#F0A283",
              "ok": "#3FB950", "warn": "#D29922"}
    step, total = 0.45, len(lines) * 0.45 + 4
    rows = []
    for i, (prompt, text, kind) in enumerate(lines):
        y = 68 + i * 21
        start = i * step / total * 100
        rows.append(
            f'<g class="ln" style="animation-delay:0s;animation-name:a{i}">'
            f'<text x="24" y="{y}"><tspan fill="#7EE787">{esc(prompt)}</tspan>'
            f'<tspan fill="{colors[kind]}"{" font-weight=\"600\"" if kind == "cmd" else ""}>{esc(text)}</tspan></text></g>')
    keyframes = "\n".join(
        f"@keyframes a{i} {{ 0%, {i * step / total * 100:.2f}% {{ opacity: 0 }} "
        f"{(i * step + .15) / total * 100:.2f}%, 97% {{ opacity: 1 }} 100% {{ opacity: 0 }} }}"
        for i in range(len(lines)))
    h = 68 + len(lines) * 21 + 10
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 {h}" width="760" height="{h}" role="img" aria-label="kapsul terminal demo">
  <title>kapsul tasks / queue / review approve</title>
  <style>
    text {{ font-family: {MONO}; font-size: 13px; white-space: pre; }}
    .ln {{ animation-duration: {total:.1f}s; animation-iteration-count: infinite; animation-timing-function: linear; }}
    {keyframes}
    @media (prefers-reduced-motion: reduce) {{ .ln {{ animation: none }} }}
  </style>
  <rect width="760" height="{h}" rx="12" fill="#0D1117"/>
  <rect width="760" height="34" rx="12" fill="#161B22"/>
  <rect y="22" width="760" height="12" fill="#161B22"/>
  <circle cx="22" cy="17" r="6" fill="#FF5F57"/><circle cx="42" cy="17" r="6" fill="#FEBC2E"/><circle cx="62" cy="17" r="6" fill="#28C840"/>
  <text x="380" y="22" text-anchor="middle" fill="#8B949E" style="font-family:{SANS};font-size:12.5px">kapsul</text>
  {''.join(rows)}
</svg>
'''


(OUT / "hero.svg").write_text(hero("tr"), encoding="utf-8")
(OUT / "hero.en.svg").write_text(hero("en"), encoding="utf-8")
(OUT / "flow.svg").write_text(flow("tr"), encoding="utf-8")
(OUT / "flow.en.svg").write_text(flow("en"), encoding="utf-8")
(OUT / "terminal.svg").write_text(terminal(), encoding="utf-8")
print("written:", ", ".join(sorted(p.name for p in OUT.glob("*.svg"))))
