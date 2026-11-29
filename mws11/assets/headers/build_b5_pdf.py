"""
Reusable B5 (182 x 257 mm) 8-page Ink-Saving Reading & Vocabulary PDF Builder.
Reads two parts from tiger-reading-viewer/mws11/index.html, pairs each scene card
with its illustration + English text + inline vocabulary, places Row 1 Header on Page 1
and Row 2 Story Map on Page 8, and prints to a 300DPI-grade B5 PDF via headless Chrome.
"""
import argparse
import os
import re
import subprocess
from pathlib import Path
from bs4 import BeautifulSoup
import fitz  # PyMuPDF


# Supplementary vocabulary so every scene card has at least 2 useful vocab items
EXTRA_VOCAB = {
    "2-1-scene-02": [
        {"term": "way of saying", "ko": "~라고 말하는 방식", "en": "a particular manner of expressing a word or idea"},
        {"term": "normal", "ko": "평범한, 보통의", "en": "usual, ordinary, and like most other people"},
    ],
    "2-1-scene-03": [
        {"term": "secret language", "ko": "비밀 언어", "en": "a special made-up way of talking only certain people know"},
    ],
    "2-1-scene-04": [
        {"term": "means", "ko": "~을 의미하다, 뜻하다", "en": "has a particular meaning or stands for something"},
        {"term": "sit down", "ko": "자리에 앉다", "en": "to lower your body into a seat or chair"},
    ],
    "2-1-scene-06": [
        {"term": "meaner", "ko": "더 못된, 더 심술궂은", "en": "more unkind or unfriendly than someone else"},
        {"term": "That's why", "ko": "그것이 ~한 이유이다", "en": "for that exact reason"},
    ],
    "2-1-scene-07": [
        {"term": "go near", "ko": "가까이 가다", "en": "to move or stay close to someone or something"},
        {"term": "hate the world", "ko": "세상을 다 싫어하다", "en": "to feel grumpy and annoyed at everything around you"},
    ],
    "2-1-scene-08": [
        {"term": "got on", "ko": "(버스에) 올라탔다", "en": "stepped onto a bus, train, or other vehicle"},
    ],
    "2-2-scene-01": [
        {"term": "melt", "ko": "녹이다", "en": "to turn something solid into liquid using heat"},
    ],
    "2-2-scene-02": [
        {"term": "annoying", "ko": "짜증 나는, 성가신", "en": "making someone feel bothered or irritated"},
    ],
    "2-2-scene-04": [
        {"term": "found out", "ko": "알아냈다", "en": "discovered a secret or a new piece of information"},
    ],
    "2-2-scene-07": [
        {"term": "spell", "ko": "철자를 말하다[쓰다]", "en": "to say or write the letters of a word in order"},
        {"term": "laughed", "ko": "웃었다", "en": "made happy sounds because something was funny"},
    ],
    "2-2-scene-09": [
        {"term": "decided", "ko": "결심했다, 결정했다", "en": "made a choice after thinking about something"},
        {"term": "got me mad", "ko": "나를 화나게 만들었다", "en": "made me feel angry or upset"},
    ],
    "2-2-scene-12": [
        {"term": "went back and forth", "ko": "서로 주고받으며 다투었다", "en": "argued or talked from one side to the other repeatedly"},
        {"term": "for a while", "ko": "한동안, 잠시 동안", "en": "for a short period of time"},
    ],
    "2-2-scene-14": [
        {"term": "filled with", "ko": "~으로 가득 찬", "en": "completely full of something"},
    ],
}


def highlight_term_in_paras(paras: list, term: str) -> list:
    """Wrap first un-marked occurrence of `term` in <mark>...</mark> across paragraphs."""
    pattern = re.compile(r"(?<!<mark>)\b(" + re.escape(term) + r")\b(?!</mark>)", re.IGNORECASE)
    done = False
    out = []
    for p in paras:
        if not done and f"<mark>{term.lower()}</mark>" not in p.lower():
            new_p, cnt = pattern.subn(r"<mark>\1</mark>", p, count=1)
            if cnt > 0:
                done = True
                p = new_p
        out.append(p)
    return out


CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]


def find_browser() -> str:
    for p in CHROME_CANDIDATES:
        if os.path.exists(p):
            return p
    raise FileNotFoundError("Chrome or Edge executable not found.")


def parse_part(soup: BeautifulSoup, part_id: str, base_dir: Path) -> dict:
    sec = soup.find("section", id=part_id)
    if not sec:
        raise ValueError(f"Section id='{part_id}' not found in HTML.")

    eyebrow = sec.find("div", class_="eyebrow")
    h2 = sec.find("h2")
    scenes = []

    for sc in sec.find_all("div", class_="scene"):
        label = sc.find("div", class_="scene-label")
        fig = sc.find("figure", class_="scene-art")
        img_tag = fig.find("img") if fig else None
        cap_tag = fig.find("figcaption") if fig else None

        img_src = ""
        if img_tag and img_tag.get("src"):
            img_path = (base_dir / img_tag["src"]).resolve()
            img_src = img_path.as_uri()

        # Collect direct <p> elements (story text, preserving <mark>)
        paras = []
        for child in sc.find_all("p", recursive=False):
            # Strip title/tabindex from <mark> for clean print HTML
            for mk in child.find_all("mark"):
                mk.attrs = {}
            paras.append(child.decode_contents().strip())

        # Collect scene vocabulary
        words = []
        words_div = sc.find("div", class_="words")
        if words_div:
            for wrow in words_div.find_all("div", recursive=False):
                st = wrow.find("strong")
                sp = wrow.find("span")
                sm = wrow.find("small", class_="en-def")
                if st:
                    words.append(
                        {
                            "term": st.get_text(strip=True),
                            "ko": sp.get_text(strip=True) if sp else "",
                            "en": sm.get_text(strip=True) if sm else "",
                        }
                    )

        # Ensure at least 2 vocabulary items per scene using EXTRA_VOCAB
        sid = sc.get("id", "")
        existing_terms = {w["term"].lower() for w in words}
        for ex in EXTRA_VOCAB.get(sid, []):
            if ex["term"].lower() not in existing_terms:
                words.append(ex)
                existing_terms.add(ex["term"].lower())
                paras = highlight_term_in_paras(paras, ex["term"])

        # Sort vocabulary items in exact order of appearance in the scene text
        plain_text = " ".join(BeautifulSoup(p, "html.parser").get_text(" ") for p in paras).lower()
        def _appear_pos(w):
            pos = plain_text.find(w["term"].lower())
            return pos if pos != -1 else 10**9
        words.sort(key=_appear_pos)

        scenes.append(
            {
                "id": sid,
                "label": label.get_text(strip=True) if label else "",
                "num": (label.get_text(strip=True).split("·")[0].replace("SCENE", "").strip() if label else ""),
                "code": cap_tag.get_text(strip=True) if cap_tag else "",
                "img_uri": img_src,
                "paras": paras,
                "words": words,
            }
        )

    return {
        "id": part_id,
        "eyebrow": eyebrow.get_text(strip=True) if eyebrow else f"PART {part_id}",
        "title": h2.get_text(strip=True) if h2 else "",
        "scenes": scenes,
    }


def split_scenes_into_4_pages(scenes: list, has_banner_first: bool = False, has_banner_last: bool = False) -> list:
    """
    Distribute scenes of one part across 4 pages cleanly.
    - If page 1 has Row 1 Header: prefer [3, 4, 4, 3] for 14 scenes.
    - If page 4 has Row 2 Story Map: prefer [4, 4, 3, 3] or [4, 4, 4, 2] for 14 scenes.
    """
    n = len(scenes)
    if n == 14:
        if has_banner_first and not has_banner_last:
            counts = [3, 4, 4, 3]
        elif has_banner_last and not has_banner_first:
            counts = [4, 4, 3, 3]
        else:
            counts = [3, 4, 4, 3]
    else:
        # Generic balanced split across 4 pages
        weights = [0.78 if has_banner_first else 1.0, 1.0, 1.0, 0.72 if has_banner_last else 1.0]
        total_w = sum(weights)
        raw = [max(1, round(n * w / total_w)) for w in weights]
        while sum(raw) > n:
            idx = raw.index(max(raw))
            raw[idx] -= 1
        while sum(raw) < n:
            idx = raw.index(min(raw))
            raw[idx] += 1
        counts = raw

    pages = []
    pos = 0
    for c in counts:
        pages.append(scenes[pos : pos + c])
        pos += c
    return pages


def render_scene_card(scene: dict) -> str:
    paras_html = "".join(f"<p>{p}</p>" for p in scene["paras"])
    vocab_html = ""
    if scene["words"]:
        items = []
        for w in scene["words"]:
            en_part = f' <span class="v-en">— {w["en"]}</span>' if w["en"] else ""
            items.append(
                f'<div class="v-item"><span class="v-term">{w["term"]}</span>'
                f'<span class="v-ko">{w["ko"]}</span>{en_part}</div>'
            )
        vocab_html = f'<div class="vocab-strip">{"".join(items)}</div>'

    return f"""
    <article class="scene-card">
      <div class="scene-main">
        <div class="scene-thumb">
          <img src="{scene["img_uri"]}" alt="{scene["code"]}">
          <span class="scene-num">{scene["num"]}</span>
        </div>
        <div class="scene-text">
          {paras_html}
        </div>
      </div>
      {vocab_html}
    </article>
    """


def build_html(part_a: dict, part_b: dict, header1_uri: str, header2_uri: str) -> str:
    pages_a = split_scenes_into_4_pages(part_a["scenes"], has_banner_first=True, has_banner_last=False)
    pages_b = split_scenes_into_4_pages(part_b["scenes"], has_banner_first=False, has_banner_last=True)

    all_pages_html = []

    # Pages 1..4 (Part A)
    for idx, sc_list in enumerate(pages_a, start=1):
        side_cls = "odd" if idx % 2 == 1 else "even"
        ws_label = "WORKSHEET 1" if idx <= 2 else "WORKSHEET 2"
        top_block = ""
        if idx == 1:
            top_block = f'<div class="banner-wrap"><img src="{header1_uri}" alt="Header"></div>'
        else:
            top_block = f"""
            <div class="running-head">
              <span class="rh-left">{part_a["title"]}</span>
              <span class="rh-right">{part_a["eyebrow"]} · {ws_label}</span>
            </div>
            """

        bottom_extra = ""
        if idx == 4:
            bottom_extra = """
            <div class="check-bar">
              <span><strong>Part 2-1 Reading Check</strong></span>
              <span>☐ 1st Read &nbsp;&nbsp; ☐ 2nd Read &nbsp;&nbsp; ☐ 3rd Read &nbsp;&nbsp; | &nbsp;&nbsp; Date: ____ / ____</span>
            </div>
            """

        cards = "\n".join(render_scene_card(s) for s in sc_list)
        all_pages_html.append(
            f"""
            <section class="page {side_cls}">
              {top_block}
              <div class="scenes-stack">
                {cards}
              </div>
              {bottom_extra}
              <footer class="page-foot">
                <span>My Weird School #11 · Reading &amp; Vocabulary</span>
                <span class="pg-num">{idx} / 8</span>
              </footer>
            </section>
            """
        )

    # Pages 5..8 (Part B)
    for idx_b, sc_list in enumerate(pages_b, start=1):
        pnum = 4 + idx_b
        side_cls = "odd" if pnum % 2 == 1 else "even"
        ws_label = "WORKSHEET 3" if pnum <= 6 else "WORKSHEET 4"

        if pnum == 5:
            top_block = f"""
            <div class="part-divider">
              <span class="pd-badge">{part_b["eyebrow"]}</span>
              <span class="pd-title">{part_b["title"]}</span>
              <span class="pd-ws">{ws_label}</span>
            </div>
            """
        else:
            top_block = f"""
            <div class="running-head">
              <span class="rh-left">{part_b["title"]}</span>
              <span class="rh-right">{part_b["eyebrow"]} · {ws_label}</span>
            </div>
            """

        bottom_extra = ""
        if pnum == 8:
            bottom_extra = f"""
            <div class="check-bar">
              <span><strong>Part 2-2 Reading Check</strong></span>
              <span>☐ 1st Read &nbsp;&nbsp; ☐ 2nd Read &nbsp;&nbsp; ☐ 3rd Read &nbsp;&nbsp; | &nbsp;&nbsp; Date: ____ / ____</span>
            </div>
            <div class="banner-wrap bottom-map"><img src="{header2_uri}" alt="Chapter Story Map"></div>
            """

        cards = "\n".join(render_scene_card(s) for s in sc_list)
        all_pages_html.append(
            f"""
            <section class="page {side_cls}">
              {top_block}
              <div class="scenes-stack">
                {cards}
              </div>
              {bottom_extra}
              <footer class="page-foot">
                <span>My Weird School #11 · Reading &amp; Vocabulary</span>
                <span class="pg-num">{pnum} / 8</span>
              </footer>
            </section>
            """
        )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{part_a["title"]} — B5 8-Page Reading Pack</title>
<style>
  @page {{
    size: 182mm 257mm;
    margin: 0;
  }}
  * {{
    box-sizing: border-box;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}
  html, body {{
    margin: 0;
    padding: 0;
    background: #ffffff;
    color: #1f1a17;
    font-family: "Segoe UI", "Malgun Gothic", "Apple SD Gothic Neo", sans-serif;
  }}
  .page {{
    width: 182mm;
    height: 257mm;
    padding: 0;
    background: #ffffff;
    position: relative;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    page-break-after: always;
    break-after: page;
    --text-pt: 10.5pt;
    --vocab-pt: 8.2pt;
    --thumb-mm: 36mm;
  }}
  .page:last-child {{
    page-break-after: auto;
    break-after: auto;
  }}
  /* Binding margin: odd pages left 7mm, even pages right 7mm (all other sides 0mm) */
  .page.odd  {{ padding: 0 0 0 7mm; }}
  .page.even {{ padding: 0 7mm 0 0; }}

  .banner-wrap {{
    width: 100%;
    margin-bottom: 1.4mm;
    flex-shrink: 0;
  }}
  .banner-wrap img {{
    display: block;
    width: 100%;
    height: auto;
    border-radius: 0;
    border: none;
    border-bottom: 0.5pt solid #d8d0c5;
  }}
  .banner-wrap.bottom-map {{
    margin-top: 1.4mm;
    margin-bottom: 0;
  }}
  .banner-wrap.bottom-map img {{
    border-bottom: none;
    border-top: 0.5pt solid #d8d0c5;
  }}

  .running-head {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    border-bottom: 0.8pt solid #2c2420;
    padding: 1.2mm 2.5mm 1mm 2.5mm;
    margin-bottom: 1.2mm;
    font-size: 7.8pt;
    flex-shrink: 0;
  }}
  .rh-left {{ font-weight: 700; color: #2c2420; }}
  .rh-right {{ font-weight: 600; color: #6b6158; letter-spacing: 0.03em; }}

  .part-divider {{
    display: flex;
    align-items: center;
    gap: 2.5mm;
    border-bottom: 0.9pt solid #2c2420;
    padding: 1.4mm 2.5mm;
    margin-bottom: 1.2mm;
    background: #ffffff;
    flex-shrink: 0;
  }}
  .pd-badge {{
    font-size: 7.6pt;
    font-weight: 800;
    color: #2c2420;
    border: 0.7pt solid #2c2420;
    border-radius: 999px;
    padding: 0.3mm 2.2mm;
    letter-spacing: 0.04em;
  }}
  .pd-title {{
    font-size: 9.2pt;
    font-weight: 800;
    color: #1f1a17;
  }}
  .pd-ws {{
    margin-left: auto;
    font-size: 7.4pt;
    font-weight: 700;
    color: #6b6158;
  }}

  .scenes-stack {{
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 1.2mm;
    padding: 0 1.2mm;
    flex: 1 1 auto;
    min-height: 0;
  }}

  /* Ink-saving crisp scene card */
  .scene-card {{
    border: 0.65pt solid #c9c1b6;
    border-radius: 3.5px;
    background: #ffffff;
    padding: 1.5mm 2.2mm;
    display: flex;
    flex-direction: column;
    gap: 1.2mm;
    flex: 1 1 auto;
    justify-content: center;
  }}
  .scene-main {{
    display: flex;
    gap: 2.6mm;
    align-items: center;
  }}
  .scene-thumb {{
    position: relative;
    width: var(--thumb-mm);
    height: var(--thumb-mm);
    flex-shrink: 0;
  }}
  .scene-thumb img {{
    display: block;
    width: 100%;
    height: 100%;
    object-fit: cover;
    border-radius: 3.5px;
    border: 0.5pt solid #d8d0c5;
  }}
  .scene-num {{
    position: absolute;
    top: 1mm;
    left: 1mm;
    background: rgba(255, 255, 255, 0.92);
    color: #2c2420;
    border: 0.5pt solid #2c2420;
    font-size: 6.8pt;
    font-weight: 800;
    padding: 0.2mm 1.3mm;
    border-radius: 2.5px;
    line-height: 1.15;
  }}
  .scene-text {{
    flex: 1 1 auto;
    min-width: 0;
    font-size: var(--text-pt);
    line-height: 1.36;
    color: #1f1a17;
  }}
  .scene-text p {{
    margin: 0 0 1.2mm 0;
  }}
  .scene-text p:last-child {{
    margin-bottom: 0;
  }}
  /* Ink-saving highlight: crisp underline + ultra-light tint */
  .scene-text mark {{
    background: #fefce8;
    color: #1f1a17;
    font-weight: 700;
    padding: 0 0.5mm;
    border-bottom: 1.15pt solid #a54524;
    border-radius: 1.5px;
  }}

  /* Attached vocabulary strip right inside each scene card */
  .vocab-strip {{
    border-top: 0.55pt dashed #cfc7bc;
    padding-top: 1.2mm;
    display: flex;
    flex-direction: column;
    gap: 0.55mm;
  }}
  .v-item {{
    font-size: var(--vocab-pt);
    line-height: 1.3;
    color: #3a332d;
  }}
  .v-term {{
    font-weight: 800;
    color: #1f1a17;
    margin-right: 1.4mm;
  }}
  .v-ko {{
    font-size: calc(var(--vocab-pt) - 2pt);
    font-weight: 600;
    color: #8c371a;
    margin-right: 1mm;
  }}
  .v-en {{
    color: #5c534b;
    font-style: italic;
  }}

  .check-bar {{
    margin: 1.2mm 1.2mm 0 1.2mm;
    border: 0.65pt dashed #8c8277;
    border-radius: 3.5px;
    padding: 1.2mm 2.6mm;
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 7.6pt;
    color: #2c2420;
    flex-shrink: 0;
  }}

  .page-foot {{
    margin-top: 1.2mm;
    padding: 1mm 2.5mm 1.2mm 2.5mm;
    border-top: 0.5pt solid #dcd5cb;
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 7pt;
    color: #7a7067;
    flex-shrink: 0;
  }}
  .pg-num {{
    font-weight: 800;
    color: #2c2420;
  }}
</style>
</head>
<body>
{"".join(all_pages_html)}
<script>
  function fitAllPages() {{
    const pages = document.querySelectorAll('.page');
    pages.forEach((page) => {{
      const stack = page.querySelector('.scenes-stack');
      if (!stack) return;
      const cards = Array.from(page.querySelectorAll('.scene-card'));
      // Lock stack height to its available flex height and let cards size naturally
      const availH = stack.clientHeight;
      const gapPx = parseFloat(getComputedStyle(stack).rowGap) || 4;
      cards.forEach(c => c.style.flex = '0 0 auto');

      // Uniform 16pt body text + 10pt vocab (8pt Korean); auto-maximize scene illustration size per page!
      page.style.setProperty('--vocab-pt', '10.0pt');
      let bodyPt = 16.0;
      let bestThumb = 28.0;

      // Step down bodyPt only if a future ultra-dense page cannot fit at 16pt even with 26mm thumbnails
      for (let tTry = 16.0; tTry >= 11.0; tTry -= 0.5) {{
        page.style.setProperty('--text-pt', tTry.toFixed(1) + 'pt');
        page.style.setProperty('--thumb-mm', '26.0mm');
        const minNeeded = cards.reduce((sum, c) => sum + c.getBoundingClientRect().height, 0) + gapPx * Math.max(0, cards.length - 1);
        if (minNeeded <= availH - 2) {{
          bodyPt = tTry;
          // Binary search for the largest square thumbnail that fills the page cleanly
          let lo = 26.0, hi = 72.0, best = 26.0;
          for (let i = 0; i < 18; i++) {{
            const mid = (lo + hi) / 2;
            page.style.setProperty('--thumb-mm', mid.toFixed(2) + 'mm');
            const needed = cards.reduce((sum, c) => sum + c.getBoundingClientRect().height, 0) + gapPx * Math.max(0, cards.length - 1);
            if (needed <= availH - 2) {{
              best = mid;
              lo = mid;
            }} else {{
              hi = mid;
            }}
          }}
          bestThumb = Math.max(26.0, best - 0.3);
          break;
        }}
      }}
      page.style.setProperty('--text-pt', bodyPt.toFixed(1) + 'pt');
      page.style.setProperty('--thumb-mm', bestThumb.toFixed(2) + 'mm');
      cards.forEach(c => c.style.flex = '1 1 auto');
    }});
  }}
  window.addEventListener('load', fitAllPages);
</script>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description="Build B5 8-page ink-saving reading PDF for 2 parts.")
    parser.add_argument("--source", required=True, help="Path to mws11/index.html")
    parser.add_argument("--parts", required=True, help="Two comma-separated part IDs, e.g. 2-1,2-2")
    parser.add_argument("--header1", required=True, help="Path to Row 1 top header PNG")
    parser.add_argument("--header2", required=True, help="Path to Row 2 bottom story map PNG")
    parser.add_argument("--out", required=True, help="Output PDF path")
    parser.add_argument("--preview-dir", default=None, help="Optional dir to render page PNG previews")
    args = parser.parse_args()

    part_ids = [p.strip() for p in args.parts.split(",")]
    if len(part_ids) != 2:
        raise ValueError("--parts must specify exactly 2 part IDs (e.g. 2-1,2-2)")

    src_path = Path(args.source).resolve()
    soup = BeautifulSoup(src_path.read_text(encoding="utf-8"), "html.parser")
    part_a = parse_part(soup, part_ids[0], src_path.parent)
    part_b = parse_part(soup, part_ids[1], src_path.parent)

    out_pdf = Path(args.out).resolve()
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    out_html = out_pdf.with_suffix(".html")

    html = build_html(
        part_a,
        part_b,
        Path(args.header1).resolve().as_uri(),
        Path(args.header2).resolve().as_uri(),
    )
    out_html.write_text(html, encoding="utf-8")

    browser = find_browser()
    cmd = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--virtual-time-budget=3000",
        "--print-to-pdf-no-header",
        f"--print-to-pdf={out_pdf}",
        out_html.as_uri(),
    ]
    subprocess.run(cmd, check=True)

    doc = fitz.open(str(out_pdf))
    print(f"PDF GENERATED: {out_pdf} | pages={len(doc)} | size={out_pdf.stat().st_size} bytes")
    for i, page in enumerate(doc):
        r = page.rect
        print(f"  Page {i+1}: {r.width*25.4/72:.1f}mm x {r.height*25.4/72:.1f}mm")

    if args.preview_dir:
        pdir = Path(args.preview_dir)
        pdir.mkdir(parents=True, exist_ok=True)
        for i, page in enumerate(doc):
            pix = page.get_pixmap(dpi=150)
            pix.save(str(pdir / f"page_{i+1:02d}.png"))
        print(f"Rendered {len(doc)} PNG previews to {pdir}")
    doc.close()


if __name__ == "__main__":
    main()
