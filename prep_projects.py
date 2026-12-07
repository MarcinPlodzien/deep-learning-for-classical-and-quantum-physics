#!/usr/bin/env python3
"""Prepare the "Projects" section of the course website from the project folders.

Everything about the projects lives in PROJECTS below. Nothing is published while
PROJECTS_READY is False: hook() then removes the generated ./projects folder and leaves
the menus alone. With PROJECTS_READY = True, hook() (called from prep_site.py after
build_pages) writes

* files:  ./projects/files/project-NN/project-NN-description.pdf
          ./projects/files/project-NN/project-NN-starter.ipynb  (with an "Open in Colab" badge)
          ./projects/files/rules_and_grading.pdf
          ./projects/files/report_template.zip  (report.tex, references.bib, fig_example.pdf,
                                                 make_example_figure.py)
          ./projects/files/report_template_preview.pdf
          ./projects/files/example/example-description.pdf, example-notebook.ipynb (with an
          "Open in Colab" badge) and example-report.pdf, the example project of EXAMPLE
* figures: ./projects/figures/project-NN/fig-K.png, the figures of each description compiled
          with LaTeX (TikZ sketches and included PDFs) and cropped; recompiled only when the
          description folder changes;
* pages:  ./projects/index.qmd (the menu), rules.qmd (converted from rules_and_rubric.tex),
          template.qmd, project-NN.qmd for every project with status "open", converted
          from description/project_description.tex with pandoc, and example.qmd for the
          example project (same conversion, with links to its notebook and report);
* menus:  a "Projects" entry in the navbar and the sidebar of ./_lectures.yml, with a separate
          "Example project" item that is not part of the numbered menu.

Only projects with status "open" get a page and files; "coming soon" projects appear in the
menu table without links. The project folders are never modified. The script can be run
alone (python3 prep_projects.py) after prep_site.py, and it is re-runnable.

Requirements: pandoc (or the one bundled with Quarto), pdflatex, pdftoppm, nbformat, Pillow.
"""
import os, re, sys, glob, shutil, hashlib, subprocess, tempfile, zipfile
import nbformat
from PIL import Image, ImageChops

HERE = os.path.dirname(os.path.abspath(__file__))
# the course folder; COURSE_DIR overrides it (used when testing a copy of the website elsewhere)
COURSE = os.environ.get("COURSE_DIR", os.path.dirname(HERE))
PROJ = os.path.join(COURSE, "Students_Projects", "2026_2027")
REPO = "MarcinPlodzien/deep-learning-for-classical-and-quantum-physics"

# the whole Projects section is published only when this is True
PROJECTS_READY = True

# num: the number students see; folder: in Students_Projects/2026_2027/Course_projects;
# title: the title in the menu table (the page takes the \title of the description);
# builds_on: lecture numbers ("4–5" is a range, "6, 8" a list);
# status: "open" (page and files published) or "coming soon" (listed without links).
PROJECTS = [
    dict(num=1, folder="01_oscillator_parameters",
         title="Physical parameters of an oscillator from its trajectory",
         builds_on="6", status="open"),
    dict(num=2, folder="02_reuploading_vs_classical_annni",
         title="Data re-uploading circuit against a classical network on measured ANNNI features",
         builds_on="12", status="open"),
    dict(num=3, folder="03_qcbm_ising_boltzmann",
         title="Quantum circuit Born machine for the Boltzmann distribution of a small Ising lattice",
         builds_on="12", status="open"),
    dict(num=4, folder="04_vqe_tfim_ground_state",
         title="Variational ground state of the transverse-field Ising chain",
         builds_on="12", status="open"),
]

# Project examples: complete worked solutions, published with their notebooks; not offered for
# credit. tag: the file and page name; path: relative to Students_Projects/2026_2027;
# notebook (and optional report): relative to path. status "open" publishes it.
SOLVED = [
    dict(tag="example-ising", path="Solved_examples/ising_phases_supervised",
         title="Ising phases with a supervised network", builds_on="4–5", status="open",
         notebook="notebook/Example_project_notebook.ipynb", report="report/example_report.pdf"),
    dict(tag="example-ising-energy", path="Solved_examples/ising_energy_cnn",
         title="Learning the Ising energy with a convolutional network", builds_on="4–5", status="open",
         notebook="solution/solution.ipynb"),
    dict(tag="example-inverse-ising", path="Solved_examples/inverse_ising_cnn",
         title="Ising couplings learned by a convolutional network", builds_on="4–5", status="open",
         notebook="notebook/Example_project_notebook.ipynb"),
    dict(tag="example-equations-of-motion", path="Solved_examples/discovering_equations_of_motion",
         title="Discovering equations of motion", builds_on="8", status="open",
         notebooks=[("-pendulum", " (pendulum)", "solution/solution_part1_pendulum.ipynb"),
                    ("-lorenz", " (Lorenz)", "solution/solution_part2_lorenz.ipynb")]),
    dict(tag="example-siamese", path="Solved_examples/siamese_networks_invariants",
         title="Discovering invariants with siamese networks", builds_on="6, 8", status="open",
         notebook="solution/solution.ipynb"),
    dict(tag="example-rbm", path="Solved_examples/rbm_ising_thermodynamics",
         title="Thermodynamics with restricted Boltzmann machines", builds_on="14", status="open",
         notebook="solution/solution.ipynb"),
    dict(tag="example-potts", path="Solved_examples/potts_order_of_transition",
         title="The order of the phase transition in the Potts model", builds_on="5–6", status="open",
         notebook="solution/solution.ipynb"),
    dict(tag="example-qgrnn", path="Solved_examples/qgrnn_quantum_dynamics",
         title="Learning quantum dynamics with a quantum graph recurrent network", builds_on="12", status="open",
         notebook="solution/solution.ipynb"),
    dict(tag="example-scinet-quantum", path="Solved_examples/scinet_quantum_states",
         title="SciNet finds how many parameters a quantum state has", builds_on="6, 12", status="open",
         notebook="solution/solution.ipynb"),
]
for _e in SOLVED:
    _e["num"] = 0

RULES_TEX = os.path.join(PROJ, "common", "rules_and_rubric.tex")
RULES_PDF = os.path.join(PROJ, "common", "rules_and_rubric.pdf")
TEMPLATE_DIR = os.path.join(PROJ, "report_template")
TEMPLATE_FILES = ["report.tex", "references.bib", "fig_example.pdf", "make_example_figure.py"]

OUT = os.path.join(HERE, "projects")
FILES = os.path.join(OUT, "files")
FIGS = os.path.join(OUT, "figures")
BTN = "{.btn .btn-outline-primary}"


# ------------------------------------------------------------------ helpers
SUBMIT_URL = "https://www.dropbox.com/request/90qo9fisli2saj4i160l"   # Dropbox file request for submissions


def run(cmd, cwd=None, check=True):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        sys.exit(f"command failed: {' '.join(cmd)}\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    return r


def pandoc_cmd():
    """pandoc from PATH, or the one bundled with Quarto."""
    if shutil.which("pandoc"):
        return ["pandoc"]
    if shutil.which("quarto"):
        return ["quarto", "pandoc"]
    sys.exit("prep_projects.py needs pandoc (or Quarto, which bundles it)")


def yq(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def open_projects():
    return [p for p in PROJECTS if p["status"] == "open"]


def pdir(p):
    if "path" in p:                           # the example project
        return os.path.join(PROJ, p["path"])
    return os.path.join(PROJ, "Course_projects", p["folder"])


def tag(p):
    return p.get("tag") or f"project-{p['num']:02d}"


def notebooks_of(p):
    """(file suffix, button label, path) of each worked notebook of a project example."""
    return p.get("notebooks") or [("", "", p["notebook"])]


def open_solved():
    return [e for e in SOLVED if e["status"] == "open"]


def example_open():
    return bool(open_solved())


def starter_of(p):
    nbs = sorted(glob.glob(os.path.join(pdir(p), "starter", "*.ipynb")))
    if len(nbs) != 1:
        sys.exit(f"project {p['num']}: expected one starter notebook, found {nbs}")
    return nbs[0]


def colab_url(rel):
    return f"https://colab.research.google.com/github/{REPO}/blob/main/{rel}"


def braced(text, pos):
    """The brace group starting at text[pos] == '{'; returns (content, end)."""
    assert text[pos] == "{", text[pos:pos + 40]
    depth, i = 0, pos
    while True:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        depth += {"{": 1, "}": -1}.get(c, 0)
        i += 1
        if depth == 0:
            return text[pos + 1:i - 1], i


def strip_comments(t):
    return re.sub(r"(?m)(?<!\\)%.*$", "", t)


def simplify_tables(t):
    """tabularx -> tabular with plain l/c/r columns, which every pandoc version reads."""
    def spec(ms):
        s = ms.group(1)
        s = re.sub(r"[<>]\{[^{}]*(\{[^{}]*\}[^{}]*)*\}", "", s)    # >{...} <{...}
        s = re.sub(r"[@!]\{[^{}]*\}", "", s)                           # @{} !{}
        s = re.sub(r"[XLp]", "l", re.sub(r"p\{[^{}]*\}", "l", s))
        return "\\begin{tabular}{" + s + "}"
    t = re.sub(r"\\begin\{tabularx\}\{[^{}]*\}\{((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}", spec, t)
    return t.replace("\\end{tabularx}", "\\end{tabular}")


def remove_command(t, name):
    """Remove every \\name{...} (with balanced braces); returns (text, list of contents)."""
    found = []
    while True:
        m = re.search(r"\\" + name + r"\s*(?=\{)", t)
        if not m:
            return t, found
        content, end = braced(t, m.end())
        found.append(content)
        t = t[:m.start()] + t[end:]


# ------------------------------------------------------------------ files
def write_with_badge(src, rel):
    """Copy the notebook src to ./rel with an "Open in Colab" badge as its first cell."""
    nb = nbformat.read(src, as_version=4)
    nb.cells = [c for c in nb.cells if c.get("id") != "web-colab-badge"]
    badge = nbformat.v4.new_markdown_cell(
        f'<a href="{colab_url(rel)}">'
        f'<img src="https://colab.research.google.com/assets/colab-badge.svg" alt="Open in Colab"></a>')
    badge.id = "web-colab-badge"          # fixed id: no churn between builds
    nb.cells = [badge] + nb.cells
    nbformat.write(nb, os.path.join(HERE, rel))


def build_projects_files():
    os.makedirs(FILES, exist_ok=True)
    for old in glob.glob(os.path.join(FILES, "project-*")) + glob.glob(os.path.join(FILES, "example")):
        shutil.rmtree(old)
    for p in open_projects():
        d = os.path.join(FILES, tag(p))
        os.makedirs(d)
        shutil.copyfile(os.path.join(pdir(p), "description", "project_description.pdf"),
                        os.path.join(d, f"{tag(p)}-description.pdf"))
        rel = f"projects/files/{tag(p)}/{tag(p)}-starter.ipynb"
        write_with_badge(starter_of(p), rel)
        print(f"project {p['num']:2d}: description PDF and starter {rel}")
    for old in glob.glob(os.path.join(FILES, "example-*")):
        shutil.rmtree(old)
    for p in open_solved():
        t, d = p["tag"], os.path.join(FILES, p["tag"])
        os.makedirs(d)
        shutil.copyfile(os.path.join(pdir(p), "description", "project_description.pdf"),
                        os.path.join(d, f"{t}-description.pdf"))
        if p.get("report"):
            shutil.copyfile(os.path.join(pdir(p), p["report"]), os.path.join(d, f"{t}-report.pdf"))
        for suf, _, nbp in notebooks_of(p):
            write_with_badge(os.path.join(pdir(p), nbp), f"projects/files/{t}/{t}-notebook{suf}.ipynb")
        print(f"project example {t}: description PDF and notebook")
    shutil.copyfile(RULES_PDF, os.path.join(FILES, "rules_and_grading.pdf"))
    zpath = os.path.join(FILES, "report_template.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for name in TEMPLATE_FILES:
            z.write(os.path.join(TEMPLATE_DIR, name), f"report_template/{name}")
    if os.path.exists(os.path.join(TEMPLATE_DIR, "report.pdf")):
        shutil.copyfile(os.path.join(TEMPLATE_DIR, "report.pdf"),
                        os.path.join(FILES, "report_template_preview.pdf"))
    print(f"projects: rules PDF and {os.path.relpath(zpath, HERE)}")


# ------------------------------------------------------------------ figures
FIG_RE = re.compile(r"\\begin\{figure\*?\}(\[[^\]]*\])?(.*?)\\end\{figure\*?\}", re.S)


def figure_parts(body):
    """(content without caption/label, caption, label) of a figure environment body."""
    content, caps = remove_command(body, "caption")
    content, labels = remove_command(content, "label")
    return content, (caps[0] if caps else ""), (labels[0] if labels else None)


def trim(png):
    img = Image.open(png).convert("RGB")
    bg = Image.new("RGB", img.size, (255, 255, 255))
    box = ImageChops.difference(img, bg).getbbox()
    if box:
        pad = 12
        box = (max(box[0] - pad, 0), max(box[1] - pad, 0),
               min(box[2] + pad, img.width), min(box[3] + pad, img.height))
        img = img.crop(box)
    img.save(png, optimize=True)


def render_figures(p, preamble, bodies):
    """Compile the figure contents of a description to PNG (one page per figure).
    Returns the list of web paths relative to ./projects, or None if compilation failed."""
    src = os.path.join(pdir(p), "description")
    out = os.path.join(FIGS, tag(p))
    doc = (preamble + "\n\\begin{document}\n\\pagestyle{empty}\n"
           + "".join(f"\\begin{{center}}\n{b}\n\\end{{center}}\n\\clearpage\n" for b in bodies)
           + "\\end{document}\n")
    h = hashlib.sha1(doc.encode())
    inputs = sorted(f for f in os.listdir(src) if os.path.isfile(os.path.join(src, f))
                    and not f.startswith("project_description.") and f.endswith((".tex", ".pdf", ".png", ".jpg")))
    for f in inputs:
        h.update(f.encode()); h.update(open(os.path.join(src, f), "rb").read())
    key = h.hexdigest()
    names = [f"fig-{k + 1}.png" for k in range(len(bodies))]
    stamp = os.path.join(out, ".source-hash")
    if (os.path.exists(stamp) and open(stamp).read() == key
            and all(os.path.exists(os.path.join(out, n)) for n in names)):
        return [f"figures/{tag(p)}/{n}" for n in names]
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)
    with tempfile.TemporaryDirectory() as tmp:
        for f in inputs:
            shutil.copyfile(os.path.join(src, f), os.path.join(tmp, f))
        open(os.path.join(tmp, "webfigs.tex"), "w").write(doc)
        r = run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "webfigs.tex"], cwd=tmp, check=False)
        pdf = os.path.join(tmp, "webfigs.pdf")
        if r.returncode != 0 or not os.path.exists(pdf):
            print(f"WARNING project {p['num']}: the figures did not compile; see the PDF\n"
                  + "\n".join(l for l in r.stdout.splitlines() if l.startswith("!"))[:1500])
            return None
        run(["pdftoppm", "-png", "-r", "170", pdf, os.path.join(tmp, "page")])
        pages = sorted(glob.glob(os.path.join(tmp, "page-*.png")))
        if len(pages) != len(bodies):
            print(f"WARNING project {p['num']}: {len(pages)} figure pages for {len(bodies)} figures")
            return None
        for page, n in zip(pages, names):
            shutil.copyfile(page, os.path.join(out, n))
            trim(os.path.join(out, n))
    open(stamp, "w").write(key)
    print(f"project {p['num']:2d}: {len(bodies)} figures compiled")
    return [f"figures/{tag(p)}/{n}" for n in names]


# ------------------------------------------------------------------ LaTeX -> Markdown
BOX_START, BOX_END = "WEBBOXSTARTMARK", "WEBBOXENDMARK"


def number_and_convert(p, tex):
    """Prepare the LaTeX of a description for pandoc and convert it to Markdown.
    Returns (title, markdown)."""
    tex = strip_comments(tex)
    mnum = re.search(r"\\newcommand\{\\projnum\}\{(\d+)\}", tex)
    if mnum:                                   # expand the project number macros before pandoc
        k = int(mnum.group(1))
        tex = re.sub(r"\\newcommand\{\\proj(num|pad)\}\{[^\n]*\}\n?", "", tex)
        for pat, val in [(r"\ifnum\projnum<10 0\fi\projnum", f"{k:02d}"), (r"\projpad", f"{k:02d}"),
                         (r"\number\projnum", str(k)), (r"\projnum", str(k))]:
            tex = tex.replace(pat, val)
    preamble, rest = tex.split("\\begin{document}", 1)
    body = rest.split("\\end{document}", 1)[0]
    m = re.search(r"\\title\s*(?=\{)", preamble)
    title = braced(preamble, m.end())[0] if m else f"Project {p['num']}"
    title = " ".join(re.sub(r"\\\\(\[[^\]]*\])?", " ", title).replace("~", " ").split())
    body = body.replace("\\maketitle", "")

    # bibliography: numbered list with anchors; \cite -> [n] links
    keys = []
    mb = re.search(r"\\begin\{thebibliography\}\{[^}]*\}(.*?)\\end\{thebibliography\}", body, re.S)
    if mb:
        items = re.split(r"\\bibitem(?:\[[^\]]*\])?\{([^}]*)\}", mb.group(1))[1:]
        keys = items[0::2]
        refs = "".join(f"\\item \\hypertarget{{ref-{k}}}{{}}{t.strip()}\n" for k, t in zip(keys, items[1::2]))
        body = body[:mb.start()] + "\\section*{References}\n\\begin{enumerate}\n" + refs + "\\end{enumerate}\n" + body[mb.end():]
    num = {k: i + 1 for i, k in enumerate(keys)}

    def cite(mc):
        out = []
        for k in [k.strip() for k in mc.group(2).split(",")]:
            if k in num:
                out.append(f"\\hyperlink{{ref-{k}}}{{{num[k]}}}")
            else:
                print(f"WARNING project {p['num']}: unknown citation {k}")
                out.append("?")
        note = f", {mc.group(1)}" if mc.group(1) else ""
        return "[" + ", ".join(out) + note + "]"
    body = re.sub(r"\\cite(?:\[([^\]]*)\])?\{([^}]*)\}", cite, body)

    labels = {}

    # equations: \tag{n} as in the PDF (article: one counter for the document)
    neq = 0

    def eq(me):
        nonlocal neq
        star, content = me.group(1), me.group(2)
        content, labs = remove_command(content, "label")
        if star or re.search(r"\\(nonumber|notag)\b", content):
            content = re.sub(r"\\(nonumber|notag)\b", "", content)
            return f"\\[\n{content.strip()}\n\\]"
        neq += 1
        for l in labs:
            labels[l] = str(neq)
        return f"\\[\n{content.strip()}\n\\tag{{{neq}}}\n\\]"
    body = re.sub(r"\\begin\{equation(\*?)\}(.*?)\\end\{equation\*?\}", eq, body, flags=re.S)

    # sections, figures and tables: numbers and labels
    counters = {"section": 0, "subsection": 0, "subsubsection": 0}
    current, nfig, ntab, env = "", 0, 0, None
    pieces, pos = [], 0
    tok = re.compile(r"\\(section|subsection|subsubsection)(\*?)\s*(?=\{)|\\begin\{(figure|table)\*?\}|"
                     r"\\end\{(figure|table)\*?\}|\\label\{([^}]*)\}")
    for mt in tok.finditer(body):
        pieces.append(body[pos:mt.start()])
        pos = mt.end()
        if mt.group(1):
            level, star = mt.group(1), mt.group(2)
            if not star:
                counters[level] += 1
                if level == "section":
                    counters["subsection"] = counters["subsubsection"] = 0
                elif level == "subsection":
                    counters["subsubsection"] = 0
                parts = [counters["section"], counters["subsection"], counters["subsubsection"]]
                depth = ["section", "subsection", "subsubsection"].index(level) + 1
                current = ".".join(str(x) for x in parts[:depth])
                heading, end = braced(body, mt.end())
                pieces.append(f"\\{level}{star}{{{current}~{heading}}}")
                pos = end
            else:
                pieces.append(mt.group(0))
        elif mt.group(3):
            env = mt.group(3)
            if env == "figure":
                nfig += 1
            else:
                ntab += 1
            pieces.append(mt.group(0))
        elif mt.group(4):
            env = None
            pieces.append(mt.group(0))
        else:
            lab = mt.group(5)
            labels[lab] = str(nfig) if env == "figure" else str(ntab) if env == "table" else current
            pieces.append("" if env else mt.group(0))
    pieces.append(body[pos:])
    body = "".join(pieces)

    def ref(mr):
        k = mr.group(2)
        if k not in labels:
            print(f"WARNING project {p['num']}: unknown reference {k}")
            return "??"
        return f"({labels[k]})" if mr.group(1) == "eqref" else labels[k]
    body = re.sub(r"\\(eqref|ref)\{([^}]*)\}", ref, body)

    body = simplify_tables(body)

    # tables: "Table n." in the caption
    ktab = 0

    def table(mt):
        nonlocal ktab
        ktab += 1
        return re.sub(r"\\caption\s*\{", lambda _: f"\\caption{{\\textbf{{Table {ktab}.}} ", mt.group(0), count=1)
    body = re.sub(r"\\begin\{table\*?\}.*?\\end\{table\*?\}", table, body, flags=re.S)

    # figures: compiled to PNG, caption "Figure n."
    figs = list(FIG_RE.finditer(body))
    parts = [figure_parts(f.group(2)) for f in figs]
    paths = render_figures(p, preamble, [c for c, _, _ in parts]) if figs else []
    kfig = iter(range(len(figs)))

    def figure(mf):
        k = next(kfig)
        caption = f"\\textbf{{Figure {k + 1}.}} {parts[k][1]}"
        if paths:
            return f"\\begin{{figure}}\n\\centering\n\\includegraphics{{{paths[k]}}}\n\\caption{{{caption}}}\n\\end{{figure}}"
        return f"\n\n{caption} (The figure is shown in the PDF of the description.)\n\n"
    body = FIG_RE.sub(figure, body)

    # the box "Minimum for a pass" becomes a callout
    def box(mx):
        t = re.search(r"title=\{?([^,\]}]+)", mx.group(1) or "")
        heading = t.group(1).strip() if t else ""
        return f"\n\n{BOX_START} {heading}\n\n{mx.group(2)}\n\n{BOX_END}\n\n"
    body = re.sub(r"\\begin\{tcolorbox\}(\[[^\]]*\])?(.*?)\\end\{tcolorbox\}", box, body, flags=re.S)

    # enumitem labels -> the enumerate-package form that pandoc understands
    def enum(me):
        opts = me.group(1)
        for pat, lab in [(r"\\roman\*", "i"), (r"\\Roman\*", "I"), (r"\\alph\*", "a"),
                         (r"\\Alph\*", "A"), (r"\\arabic\*", "1")]:
            ml = re.search(r"label=\{?([^,\]]*?)" + pat + r"([^,\]]*?)\}?(?=[,\]])", opts)
            if ml:
                return f"\\begin{{enumerate}}[{ml.group(1)}{lab}{ml.group(2)}]"
        return "\\begin{enumerate}"
    body = re.sub(r"\\begin\{enumerate\}(\[[^\]]*\])", enum, body)

    # run-in paragraph headings stay run-in
    body = re.sub(r"\\paragraph\*?\s*\{([^{}]*)\}", r"\\par\\noindent\\textbf{\1}\\ ", body)

    macros = "\n".join(l for l in preamble.splitlines()
                       if re.match(r"\s*\\(re)?newcommand|\s*\\DeclareMathOperator", l))
    src = macros + "\n\\begin{document}\n" + body + "\n\\end{document}\n"
    r = subprocess.run(pandoc_cmd() + ["-f", "latex", "-t", "markdown-raw_tex-raw_attribute-header_attributes+tex_math_dollars",
                                       "--wrap=none", "--shift-heading-level-by=1", "--verbose"],
                       input=src, capture_output=True, text=True, cwd=os.path.join(pdir(p), "description"))
    if r.returncode != 0:
        sys.exit(f"pandoc failed for project {p['num']}:\n{r.stderr[-2000:]}")
    skipped = sorted(set(re.findall(r"Skipped '([^']*)'", r.stderr)))
    skipped = [s for s in skipped if not re.match(r"\\(centering|small|footnotesize|noindent|setlength|vspace|medskip|smallskip|bigskip|enspace|hfill|par|label)\b", s)]
    if skipped:
        print(f"note    project {p['num']}: pandoc skipped {', '.join(s[:40] for s in skipped)}")
    md = postprocess(r.stdout)
    return title, md


def postprocess(md):
    md = re.sub(r"\\bm(?![A-Za-z])", r"\\boldsymbol", md)          # MathJax has \boldsymbol, not \bm
    md = re.sub(r"\\(toprule|midrule|bottomrule)(?![A-Za-z])", r"\\hline", md)   # booktabs rules in math arrays
    # MathJax needs braces where TeX does not: \dot\mathbf x -> \dot{\mathbf x}, \hat\boldsymbol\theta -> \hat{\boldsymbol\theta}
    md = re.sub(r"(\\(?:dot|ddot|dddot|hat|bar|tilde|vec|check|breve|widehat|widetilde|overline|underline|sqrt))\s*"
                r"(\\(?:mathbf|boldsymbol|mathrm|mathsf|mathcal|mathit|mathbb)\s*(?:\{[^{}]*\}|\\[A-Za-z]+|[A-Za-z0-9]))",
                r"\1{\2}", md)
    # reference anchors: an empty span before the text of each item
    md = re.sub(r"(?m)^(\d+\.\s+)::: \{#(ref-[^}]+)\}\n\s*:::\n\n\s*", r"\1[]{#\2}", md)
    out = []
    for line in md.splitlines():
        if line.startswith(BOX_START):
            heading = line[len(BOX_START):].strip()
            out.append("::: {.callout-important icon=false}")
            if heading:
                out.append(f"## {heading}\n")
        elif line.strip() == BOX_END:
            out.append(":::")
        else:
            out.append(line)
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ pages
def lectures_link(builds_on, prefix):
    nums = re.findall(r"\d+", builds_on)
    def link(m):
        page = f"lectures/lecture-{int(m.group(0)):02d}.qmd"
        return f"[{m.group(0)}]({prefix}{page})" if os.path.exists(os.path.join(HERE, page)) else m.group(0)
    text = re.sub(r"\d+", link, builds_on).replace(", ", " and ")
    return ("Lectures " if len(nums) > 1 else "Lecture ") + text


def rules_markdown():
    tex = simplify_tables(strip_comments(open(RULES_TEX).read()).replace("\\maketitle", ""))
    tabs = {}
    for k, mt in enumerate(re.finditer(r"\\begin\{table\}.*?\\end\{table\}", tex, re.S)):
        ml = re.search(r"\\label\{([^}]*)\}", mt.group(0))
        if ml:
            tabs[ml.group(1)] = str(k + 1)
    ktab = iter(range(1, 100))
    tex = re.sub(r"\\begin\{table\}.*?\\end\{table\}",
                 lambda mt: re.sub(r"\\caption\s*\{", lambda _: f"\\caption{{\\textbf{{Table {next(ktab)}.}} ", mt.group(0), count=1),
                 tex, flags=re.S)
    tex = re.sub(r"\\ref\{([^}]*)\}", lambda mr: tabs.get(mr.group(1), "??"), tex)
    r = subprocess.run(pandoc_cmd() + ["-f", "latex", "-t", "markdown-raw_tex-header_attributes", "--wrap=none",
                                       "--shift-heading-level-by=1"],
                       input=tex, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"pandoc failed for the rules:\n{r.stderr[-2000:]}")
    md = r.stdout
    md = re.sub(r"(?s)^---\n.*?\n---\n", "", md)          # pandoc's title block
    return md


def build_projects_pages():
    os.makedirs(OUT, exist_ok=True)
    for old in glob.glob(os.path.join(OUT, "*.qmd")):
        os.remove(old)
    opened = open_projects()

    # one page per open project
    titles = {}
    for p in opened:
        title, md = number_and_convert(p, open(os.path.join(pdir(p), "description", "project_description.tex")).read())
        titles[p["num"]] = title
        short = re.sub(r"^Project\s+\d+\s*[:.]\s*", "", title)
        if short != p["title"]:
            print(f"note    project {p['num']}: description title \"{short}\" differs from the menu title \"{p['title']}\"")
        rel = f"projects/files/{tag(p)}/{tag(p)}-starter.ipynb"
        head = [f"---\ntitle: {yq(title)}\ntoc: true\ntoc-depth: 2\ncode-tools: false\n---\n",
                f"This project builds on {lectures_link(p['builds_on'], '../')}. The rules and the grading are on the "
                "page [Rules and grading](rules.qmd), and the report is written in the "
                "[report template](template.qmd). The text below is the project description; "
                "the PDF has the same content.\n",
                f"[Description (PDF)](files/{tag(p)}/{tag(p)}-description.pdf){BTN} "
                f"[Starter notebook in Colab]({colab_url(rel)}){BTN} "
                f"[Download the starter notebook](files/{tag(p)}/{tag(p)}-starter.ipynb)"
                f"{{.btn .btn-outline-primary download=\"{tag(p)}-starter.ipynb\"}}\n"]
        open(os.path.join(OUT, f"{tag(p)}.qmd"), "w").write("\n".join(head) + "\n" + md)
        print(f"page    projects/{tag(p)}.qmd")

    # project examples: same conversion, with links to the worked notebook
    srows = []
    for p in open_solved():
        t = p["tag"]
        title, md = number_and_convert(p, open(os.path.join(pdir(p), "description", "project_description.tex")).read())
        title = "Project example: " + p["title"]
        nbs = notebooks_of(p)
        rel = f"projects/files/{t}/{t}-notebook{nbs[0][0]}.ipynb"
        buttons = " ".join(
            f"[Worked solution{lab} in Colab]({colab_url(f'projects/files/{t}/{t}-notebook{suf}.ipynb')}){BTN} "
            f"[Download{lab.lower() or ' the worked notebook'}](files/{t}/{t}-notebook{suf}.ipynb)"
            f"{{.btn .btn-outline-primary download=\"{t}-notebook{suf}.ipynb\"}}" for suf, lab, _ in nbs)
        head = [f"---\ntitle: {yq(title)}\ntoc: true\ntoc-depth: 2\ncode-tools: false\n---\n",
                f"This example builds on {lectures_link(p['builds_on'], '../')}. It is solved in full and is "
                "not offered for credit. It shows how a physics question is turned into a learning problem and "
                "answered step by step. Read the problem statement below first, try to plan your own approach, "
                "and then follow the worked notebook, which contains the complete solution with its results.\n"
                + ("This example also comes with an example report, and its statement keeps the grading box of a "
                   "project, to show what a submission graded 5.0 contains.\n" if p.get("report") else ""),
                f"[Problem statement (PDF)](files/{t}/{t}-description.pdf){BTN} "
                + buttons
                + (f" [Example report (PDF)](files/{t}/{t}-report.pdf){BTN}" if p.get("report") else "") + "\n"]
        open(os.path.join(OUT, f"{t}.qmd"), "w").write("\n".join(head) + "\n" + md)
        srows.append(f"| [{p['title']}]({t}.qmd) | {lectures_link(p['builds_on'], '../')} | "
                     f"[PDF](files/{t}/{t}-description.pdf) · [Colab]({colab_url(rel)}) |")
        print(f"page    projects/{t}.qmd")
    if srows:
        sidx = ["---\ntitle: \"Project examples\"\ntoc: false\ncode-tools: false\n---\n",
                "Each project example poses a physics question and answers it in full with a neural network or a "
                "quantum circuit. The problem statement explains the physics, the data and what has to be found; "
                "the worked notebook shows how the problem is tackled, from generating the data to checking the "
                "result against a known reference. The examples are not offered for credit. They show the "
                "expected level of the [credit projects](index.qmd); the first one also comes with an example "
                "report written in the [report template](template.qmd).\n",
                "| Example | Builds on | Statement and worked solution |", "|---|---|---|", *srows, ""]
        open(os.path.join(OUT, "solved.qmd"), "w").write("\n".join(sidx))

    # menu
    rows = []
    for p in PROJECTS:
        if p["status"] == "open":
            rel = f"projects/files/{tag(p)}/{tag(p)}-starter.ipynb"
            rows.append(f"| {p['num']} | [{p['title']}]({tag(p)}.qmd) | {lectures_link(p['builds_on'], '../')} | "
                        f"[PDF](files/{tag(p)}/{tag(p)}-description.pdf) · [Colab]({colab_url(rel)}) |")
        else:
            rows.append(f"| {p['num']} | {p['title']} *(coming soon)* | {lectures_link(p['builds_on'], '../')} | |")
    index = ["---\ntitle: \"Credit projects\"\ntoc: false\ncode-tools: false\n---\n",
             "The course ends with a project in which each of you answers one physical question with a neural "
             "network. You choose one project from the table and announce your choice to the lecturer by e-mail, at the "
             "latest on 3 January 2027. Each project has a description, which is also available as a PDF, and a "
             "starter notebook that runs on Google Colab or on a laptop.\n",
             "The finished project is uploaded as one ZIP archive named `PROJECT_NN_SURNAME_NAME.zip`, for "
             "example `PROJECT_03_KOWALSKI_JAN.zip`, through the course's "
             "[Dropbox file request](" + SUBMIT_URL + "), which needs no Dropbox account. The archive holds the "
             "executed notebook and the report PDF with its sources, all under the same name, as the page "
             "[Rules and grading](rules.qmd) describes. The file request closes on **17 January 2027**, the final "
             "deadline for every project.\n",
             "[Submit a project](" + SUBMIT_URL + "){.btn .btn-primary} "
             "[Rules and grading](rules.qmd){.btn .btn-outline-primary} "
             "[Report template](template.qmd){.btn .btn-outline-primary}"
             + (" [Project examples](solved.qmd){.btn .btn-outline-primary}" if example_open() else "") + "\n",
             *(["The [project examples](solved.qmd) are complete worked solutions of other problems, published "
                "with their notebooks, which show how a problem is tackled and the expected level of a "
                "submission. They are not offered for credit.\n"] if example_open() else []),
             "| No. | Project | Builds on | Description and starter |", "|---|---|---|---|", *rows, ""]
    open(os.path.join(OUT, "index.qmd"), "w").write("\n".join(index))

    # rules
    rules = ["---\ntitle: \"Rules and grading\"\ntoc: true\ncode-tools: false\n---\n",
             f"[Rules and grading (PDF)](files/rules_and_grading.pdf){BTN}\n", rules_markdown()]
    open(os.path.join(OUT, "rules.qmd"), "w").write("\n".join(rules))

    # report template
    preview = os.path.exists(os.path.join(TEMPLATE_DIR, "report.pdf"))
    template = [
        "---\ntitle: \"Report template\"\ntoc: false\ncode-tools: false\n---\n",
        f"[Download the template (zip)](files/report_template.zip){BTN}"
        + (f" [The compiled template (PDF)](files/report_template_preview.pdf){BTN}" if preview else "") + "\n",
        "The report is a short paper in the style of Physical Review A, four to six pages long including figures, "
        "written with REVTeX 4.2. The zip file contains the folder `report_template` with four files.\n",
        "| File | Content |", "|---|---|",
        "| `report.tex` | the report, with every section of the paper |",
        "| `references.bib` | the bibliography in BibTeX format |",
        "| `fig_example.pdf` | an example figure at the width of one column |",
        "| `make_example_figure.py` | the Python script that draws the example figure |", "",
        "Every section of `report.tex` starts with a guidance paragraph in blue, which says what the section "
        "contains, what stays out and how long it typically is, followed by an example in grey. You replace both "
        "by your own text and finally delete the two macros `\\guide` and `\\example`. A writing checklist at the "
        "top of the file lists what is checked before you submit. The example figure and the example table show "
        "the expected quality and are replaced by your own.\n",
        "The template compiles on a computer with a LaTeX installation with the four commands\n",
        "```bash\npdflatex report\nbibtex report\npdflatex report\npdflatex report\n```\n",
        "It also compiles without changes on [Overleaf](https://www.overleaf.com) after you upload the zip file "
        "as a new project. Each reference you cite goes into `references.bib` with its DOI. The figures of the "
        "report are produced by your notebook; `make_example_figure.py` shows how to save a figure as a PDF at "
        "the width of one column.\n",
        "The sections of the report and the grading are described on the page [Rules and grading](rules.qmd).\n"]
    open(os.path.join(OUT, "template.qmd"), "w").write("\n".join(template))
    print("page    projects/index.qmd, rules.qmd, template.qmd")


# ------------------------------------------------------------------ menus
def add_to_menus():
    """Insert the Credit projects and Project examples entries into the navbar and the sidebar
    of _lectures.yml (written by prep_site.build_pages), before "Resources"."""
    path = os.path.join(HERE, "_lectures.yml")
    lines = open(path).read().split("\n")
    if any("projects/index.qmd" in l for l in lines):
        return
    nav, side = [], []
    if example_open():                       # project examples first, credit projects last
        nav += ["      - text: \"Project examples\"", "        menu:",
                "          - text: \"All project examples\"", "            href: projects/solved.qmd",
                *[x for p in open_solved() for x in (f"          - text: {yq(p['title'])}",
                                                     f"            href: projects/{p['tag']}.qmd")]]
        side += ["      - section: \"Project examples\"", "        href: projects/solved.qmd", "        contents:",
                 *[f"          - projects/{p['tag']}.qmd" for p in open_solved()]]
    nav += ["      - text: \"Credit projects\"", "        menu:",
            "          - text: \"All credit projects\"", "            href: projects/index.qmd",
            *[x for p in open_projects() for x in (f"          - text: {yq(f'Project {p["num"]}: ' + p['title'])}",
                                                   f"            href: projects/{tag(p)}.qmd")],
            "          - text: \"Rules and grading\"", "            href: projects/rules.qmd",
            "          - text: \"Report template\"", "            href: projects/template.qmd"]
    side += ["      - section: \"Credit projects\"", "        href: projects/index.qmd", "        contents:",
             *[f"          - projects/{tag(p)}.qmd" for p in open_projects()],
             "          - projects/rules.qmd", "          - projects/template.qmd"]
    res = [i for i, l in enumerate(lines) if l.strip() == '- text: "Resources"']
    if len(res) != 2:
        print("WARNING: _lectures.yml has an unexpected form; the project menus were not added")
        return
    lines = lines[:res[0]] + nav + lines[res[0]:res[1]] + side + lines[res[1]:]
    open(path, "w").write("\n".join(lines))
    print("menus   Credit projects and Project examples added to _lectures.yml")


def hook():
    """Called from prep_site.py after build_pages(). Publishes the Projects section only
    when PROJECTS_READY is True; otherwise removes the generated ./projects folder."""
    if not PROJECTS_READY:
        if os.path.isdir(OUT):
            shutil.rmtree(OUT)
        print("projects: not published (PROJECTS_READY = False)")
        return
    build_projects_files()
    build_projects_pages()
    add_to_menus()


if __name__ == "__main__":
    if "--force" in sys.argv:          # test run with PROJECTS_READY = True
        PROJECTS_READY = True
    hook()
