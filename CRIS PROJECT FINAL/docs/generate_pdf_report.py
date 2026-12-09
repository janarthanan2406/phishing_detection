"""Generates docs/CRIS_Interception_Development_Report.pdf (design report of the link interception).

Run from anywhere:  python docs/generate_pdf_report.py
"""

import os

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super(NumberedCanvas, self).__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super(NumberedCanvas, self).showPage()
        super(NumberedCanvas, self).save()

    def draw_page_decorations(self, page_count):
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#64748B"))

        # Suppress headers/footers on title page (Page 1)
        if self._pageNumber > 1:
            # Header
            self.drawString(
                54, 750, "CRIS Link Interception System — Technical Development & Workflow Report"
            )
            self.setStrokeColor(colors.HexColor("#CBD5E1"))
            self.setLineWidth(0.5)
            self.line(54, 742, 558, 742)

            # Footer
            self.line(54, 45, 558, 45)
            self.drawString(
                54, 32, "Confidential — Cyber Risk Analysis and Intelligence System Project"
            )
            page_text = f"Page {self._pageNumber} of {page_count}"
            self.drawRightString(558, 32, page_text)

        self.restoreState()


def build_pdf(filename):
    doc = SimpleDocTemplate(
        filename, pagesize=letter, leftMargin=54, rightMargin=54, topMargin=54, bottomMargin=54
    )

    styles = getSampleStyleSheet()

    # Custom styles
    c_navy = colors.HexColor("#0F172A")
    c_blue = colors.HexColor("#1E40AF")
    c_accent = colors.HexColor("#2563EB")
    c_dark = colors.HexColor("#334155")
    c_light = colors.HexColor("#F8FAFC")
    c_border = colors.HexColor("#E2E8F0")

    title_style = ParagraphStyle(
        "CoverTitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=24,
        leading=28,
        textColor=c_navy,
        spaceAfter=8,
    )

    subtitle_style = ParagraphStyle(
        "CoverSubTitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=12,
        leading=16,
        textColor=c_blue,
        spaceAfter=15,
    )

    meta_style = ParagraphStyle(
        "CoverMeta",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#64748B"),
    )

    h1_style = ParagraphStyle(
        "Heading1_Custom",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=14,
        leading=18,
        textColor=c_navy,
        spaceBefore=16,
        spaceAfter=8,
        keepWithNext=True,
    )

    h2_style = ParagraphStyle(
        "Heading2_Custom",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=15,
        textColor=c_blue,
        spaceBefore=12,
        spaceAfter=6,
        keepWithNext=True,
    )

    body_style = ParagraphStyle(
        "Body_Custom",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=9.5,
        leading=14,
        textColor=c_dark,
        spaceAfter=6,
    )

    bullet_style = ParagraphStyle(
        "Bullet_Custom", parent=body_style, leftIndent=15, firstLineIndent=-10, spaceAfter=4
    )

    code_style = ParagraphStyle(
        "Code_Custom",
        parent=styles["Normal"],
        fontName="Courier",
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#0F172A"),
        backColor=colors.HexColor("#F1F5F9"),
        borderColor=c_border,
        borderWidth=0.5,
        borderPadding=6,
        spaceBefore=6,
        spaceAfter=8,
    )

    table_cell_style = ParagraphStyle(
        "TableCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
        textColor=c_dark,
    )

    table_header_style = ParagraphStyle(
        "TableHeader",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8.5,
        leading=11,
        textColor=colors.white,
    )

    story = []

    # Title Banner
    story.append(Paragraph("Cyber Risk Analysis and Intelligence System (CRIS)", title_style))
    story.append(
        Paragraph(
            "End-to-End Link Interception Architecture & Technical Workflow Report", subtitle_style
        )
    )
    story.append(
        HRFlowable(width="100%", thickness=1.5, color=c_accent, spaceBefore=0, spaceAfter=10)
    )

    meta_text = "<b>Author/System:</b> CRIS Engineering Team &nbsp;|&nbsp; <b>Scope:</b> Chrome & Windows Dual-Layer Interceptor &nbsp;|&nbsp; <b>Status:</b> Fully Operational"
    story.append(Paragraph(meta_text, meta_style))
    story.append(Spacer(1, 14))

    # 1. Executive Summary & Baseline Overview
    story.append(Paragraph("1. Executive Summary & Baseline Overview", h1_style))
    story.append(
        Paragraph(
            "Before the link interception subsystem was developed, CRIS existed as a fully functional standalone web application running on <code>http://127.0.0.1:5000</code>. The baseline system allowed users to manually submit URLs for risk scoring (powered by an in-memory <code>RandomForestClassifier</code> and heuristic rules) or paste email content for spam classification (powered by <code>TF-IDF + LogisticRegression</code>). It also included ReportLab PDF reporting, an Activity Vault history log, and threat analytics. (These baseline models were later replaced by the CRIS v3.1 logistic-regression models trained on public data; the interception layer described here calls the same <code>predict_url</code> function and is unchanged.)",
            body_style,
        )
    )
    story.append(
        Paragraph(
            "<b>The Baseline Limitation:</b> The baseline application relied entirely on user initiative. If a user received a malicious link in an email, chat application, or web page and simply clicked it, the underlying browser or operating system would immediately navigate directly to the target website, exposing the user to phishing before CRIS could inspect the URL.",
            body_style,
        )
    )
    story.append(
        Paragraph(
            "<b>The Interception Goal:</b> We introduced an automated, pre-navigation link interception system that catches clicked links before connection establishment, inspects the URL using CRIS, presents a warning screen (<code>app/templates/intercept.html</code>), and lets the user choose whether to <b>Continue</b> to the target site or <b>Leave</b>.",
            body_style,
        )
    )
    story.append(Spacer(1, 6))

    # 2. Why Two Interception Layers?
    story.append(Paragraph("2. Why Two Interception Layers?", h1_style))
    story.append(
        Paragraph(
            "User link clicks originate from two fundamentally distinct environments: web browser tabs and native desktop software. A single interceptor cannot cover both:",
            body_style,
        )
    )
    story.append(
        Paragraph(
            "• <b>Layer 1 — Chrome / Browser-Level Interceptor:</b> Captures links clicked inside Google Chrome web tabs (webmail, news sites, Google search result proxies). Chrome Extension APIs inspect DOM click events and cross-site domain boundaries.",
            bullet_style,
        )
    )
    story.append(
        Paragraph(
            "• <b>Layer 2 — Windows Desktop-Level Interceptor:</b> Captures links launched from external native Windows applications (WhatsApp Desktop, Microsoft Word, Telegram, Excel, PDF readers). Windows OS registry protocol handlers route <code>http://</code> and <code>https://</code> launches to <code>cris_launcher.py</code>.",
            bullet_style,
        )
    )
    story.append(Spacer(1, 6))

    # Layer Comparison Table
    matrix_data = [
        [
            Paragraph("Feature", table_header_style),
            Paragraph("Chrome-Level Interceptor (Layer 1)", table_header_style),
            Paragraph("Windows-Level Interceptor (Layer 2)", table_header_style),
        ],
        [
            Paragraph("Primary Scope", table_cell_style),
            Paragraph("Web links clicked inside Google Chrome tabs", table_cell_style),
            Paragraph("Links launched from native Windows desktop apps", table_cell_style),
        ],
        [
            Paragraph("Implementation", table_cell_style),
            Paragraph("Chrome Extension (Manifest V3)", table_cell_style),
            Paragraph(
                "Windows HKCU Registry Handler + <code>cris_launcher.py</code>", table_cell_style
            ),
        ],
        [
            Paragraph("Target Setup", table_cell_style),
            Paragraph("Chrome Extensions (<code>Load unpacked</code>)", table_cell_style),
            Paragraph(
                "<code>python register_windows_handler.py</code> + Windows Default Apps",
                table_cell_style,
            ),
        ],
        [
            Paragraph("Trigger Event", table_cell_style),
            Paragraph("Physical DOM link click / <code>webNavigation</code>", table_cell_style),
            Paragraph(
                "Windows OS <code>ShellExecute</code> for <code>http://</code> or <code>https://</code>",
                table_cell_style,
            ),
        ],
        [
            Paragraph("CRIS Target URL", table_cell_style),
            Paragraph("<code>http://127.0.0.1:5000/intercept?target=...</code>", table_cell_style),
            Paragraph(
                "<code>http://127.0.0.1:5000/intercept?target=...&source=desktop&caller_hwnd=...</code>",
                table_cell_style,
            ),
        ],
        [
            Paragraph("Captured Context", table_cell_style),
            Paragraph("Target host (www. ignored), click intent, tab ID", table_cell_style),
            Paragraph(
                "Originating desktop app Window Handle (<code>HWND</code> via <code>user32.dll</code>)",
                table_cell_style,
            ),
        ],
    ]

    t_matrix = Table(matrix_data, colWidths=[90, 205, 209])
    t_matrix.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), c_navy),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.5, c_border),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, c_light]),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(t_matrix)
    story.append(Spacer(1, 10))

    # 3. Chrome-Level Interceptor — Setup & Workflow
    story.append(Paragraph("3. Chrome-Level Interceptor — Setup & Workflow", h1_style))
    story.append(
        Paragraph(
            "The web-level interceptor is built as a Google Chrome Extension in the <code>extension/</code> folder using Manifest V3:",
            body_style,
        )
    )
    story.append(
        Paragraph(
            "• <code>manifest.json</code>: Configures permissions (<code>webNavigation</code>, <code>tabs</code>, <code>storage</code>), host permissions (<code>http://127.0.0.1:5000/*</code>), service worker (<code>background.js</code>), and content scripts.",
            bullet_style,
        )
    )
    story.append(
        Paragraph(
            "• <code>background.js</code>: Background service worker managing navigation lifecycle, approval caches (<code>approved</code> Map), loop guards, fail-open health checks (<code>analyzerIsUp()</code>), and click intent tracking.",
            bullet_style,
        )
    )
    story.append(
        Paragraph(
            "• <code>click_tracker.js</code>: Content script injected on all web pages listening for physical user clicks on <code>&lt;a&gt;</code> elements, extracting wrapped proxy URLs (Google search <code>google.com/url?q=...</code>), and checking domain boundaries (<code>isCrossSite()</code>).",
            bullet_style,
        )
    )
    story.append(
        Paragraph(
            "• <code>bridge.js</code>: Content script injected on <code>/intercept*</code> to relay Continue decisions to the service worker.",
            bullet_style,
        )
    )

    story.append(Paragraph("Actual Chrome Extension Installation Procedure:", h2_style))
    story.append(
        Paragraph(
            "1. Open Google Chrome and navigate to <code>chrome://extensions/</code>.", bullet_style
        )
    )
    story.append(
        Paragraph(
            "2. Toggle the <b>Developer mode</b> switch in the top-right corner to <b>ON</b>.",
            bullet_style,
        )
    )
    story.append(Paragraph("3. Click <b>Load unpacked</b> in the top toolbar.", bullet_style))
    story.append(
        Paragraph(
            "4. Select the project's <code>extension</code> directory (<code>FINAL-YEAR-PROJECT-CLEAN\\extension</code>).",
            bullet_style,
        )
    )
    story.append(
        Paragraph(
            "5. Confirm that <b>CRIS Link Guard</b> appears in the extensions list and is active.",
            bullet_style,
        )
    )
    story.append(Spacer(1, 6))

    # 4. Windows-Level Interceptor — Setup & Workflow
    story.append(Paragraph("4. Windows-Level Interceptor — Setup & Workflow", h1_style))
    story.append(
        Paragraph(
            "The Windows desktop interceptor captures links opened from external software (WhatsApp Desktop, Microsoft Word, Telegram, Excel, PDF readers) before Chrome opens them.",
            body_style,
        )
    )
    story.append(
        Paragraph(
            "• <code>register_windows_handler.py</code>: Configures Windows registry entries under <code>HKCU</code> to register CRIS as an HTTP/HTTPS protocol handler.",
            bullet_style,
        )
    )
    story.append(
        Paragraph(
            "• <code>cris_launcher.py</code>: Executive launcher script that receives clicked URLs from Windows, captures the originating desktop application's window handle (<code>HWND</code>), performs a fast health check, and routes requests to CRIS.",
            bullet_style,
        )
    )
    story.append(
        Paragraph(
            "• <code>cris_config.json</code>: Local JSON file generated during setup storing the path to the real browser (<code>chrome.exe</code>).",
            bullet_style,
        )
    )
    story.append(
        Paragraph(
            "• <code>app/intercept.py</code>: Flask blueprint providing <code>/intercept</code> (warning page), <code>/intercept/health</code> (health check), and <code>/intercept/leave</code> (focus restoration).",
            bullet_style,
        )
    )

    story.append(Paragraph("Actual Windows Setup & Configuration Procedure:", h2_style))
    story.append(
        Paragraph(
            '1. <b>Run Registration Script:</b> Execute <code>python register_windows_handler.py</code> in the terminal. This writes <code>CRISLauncher.HTTP</code> and <code>CRISLauncher.HTTPS</code> ProgIDs under <code>HKCU\\Software\\Classes</code> with <code>URL Protocol</code> = <code>""</code> flags, updates <code>http</code>/<code>https</code> shell open commands to <code>pythonw.exe cris_launcher.py "%1"</code>, and registers capabilities under <code>Software\\RegisteredApplications</code>.',
            bullet_style,
        )
    )
    story.append(
        Paragraph(
            "2. <b>Configure Windows Default Apps:</b> Open Windows Settings (<code>Win + I</code>) → Apps → Default apps → Set defaults by protocol for <b>HTTP</b> and <b>HTTPS</b> to <b>CRIS Link Guard Launcher</b>.",
            bullet_style,
        )
    )
    story.append(Spacer(1, 6))

    # 5. Complete End-to-End Link Processing Workflow
    story.append(Paragraph("5. Complete End-to-End Link Processing Workflow", h1_style))
    story.append(
        Paragraph(
            "When a user clicks a link in Chrome or a Windows desktop application, the end-to-end processing workflow operates as follows:",
            body_style,
        )
    )

    flow_box = (
        "USER CLICKS A LINK\n"
        "  ├─► Chrome Tab: `click_tracker.js` verifies cross-site click & intent → `background.js` redirects tab\n"
        '  └─► Desktop App (Word/WhatsApp): Windows OS → `cris_launcher.py "%1"` → Captures active HWND\n'
        "        ↓\n"
        "HEALTH CHECK (`/intercept/health`)\n"
        "  ├─► CRIS Online  ──► Route to CRIS Flask `/intercept`\n"
        "  └─► CRIS Offline ──► Fail-Open! Open target URL directly in Chrome\n"
        "        ↓\n"
        "IN-MEMORY ML RISK ANALYSIS (`app/model.py`)\n"
        "  Features scored: Length, Dots, Digits, HTTPS, IP Address, Keywords, Subdomains\n"
        "        ↓\n"
        "CRIS WARNING INTERSTITIAL (`app/templates/intercept.html`)\n"
        "  Displays Risk Score Badge (Safe/Suspicious/Dangerous) & Feature Breakdown\n"
        "        ↓\n"
        "USER DECISION\n"
        "  ├─► CONTINUE ──► Whitelists URL in session; Navigates Chrome to target website\n"
        "  └─► LEAVE    ──► Aborts navigation; Calls `/intercept/leave` with `caller_hwnd`;\n"
        "                   Restores Microsoft Word / WhatsApp Desktop window focus directly!"
    )
    story.append(Paragraph(flow_box.replace("\n", "<br/>").replace(" ", "&nbsp;"), code_style))
    story.append(Spacer(1, 6))

    # 6. Actual Issues Faced & How They Were Solved
    story.append(Paragraph("6. Actual Issues Faced & How They Were Solved", h1_style))

    issues_data = [
        [
            Paragraph("Layer", table_header_style),
            Paragraph("Problem Encountered", table_header_style),
            Paragraph("Root Cause", table_header_style),
            Paragraph("Actual Fix Implemented", table_header_style),
            Paragraph("Verified Result", table_header_style),
        ],
        [
            Paragraph("Chrome Extension", table_cell_style),
            Paragraph(
                "Over-aggressive interception on ChatGPT chat switches & YouTube video clicks",
                table_cell_style,
            ),
            Paragraph(
                "<code>webNavigation.onBeforeNavigate</code> fired on SPA client-side routing without domain checks",
                table_cell_style,
            ),
            Paragraph(
                "Added <code>isCrossSite()</code> host checks (any change of host except a www. prefix counts as cross-site) & physical click tracking in <code>click_tracker.js</code>",
                table_cell_style,
            ),
            Paragraph(
                "ChatGPT chat switching & YouTube browsing proceed normally; external links intercepted",
                table_cell_style,
            ),
        ],
        [
            Paragraph("Windows Registry", table_cell_style),
            Paragraph(
                "Windows Word links bypassed CRIS and opened directly in Edge/Chrome",
                table_cell_style,
            ),
            Paragraph(
                '<code>HKCU\\Software\\Classes\\CRISLauncher.HTTP</code> missed <code>URL Protocol</code> string value (<code>REG_SZ: ""</code>)',
                table_cell_style,
            ),
            Paragraph(
                'Updated <code>register_windows_handler.py</code> to write <code>URL Protocol</code> = <code>""</code> under ProgIDs',
                table_cell_style,
            ),
            Paragraph(
                "Windows recognizes CRISLauncher as a valid protocol handler", table_cell_style
            ),
        ],
        [
            Paragraph("Windows System", table_cell_style),
            Paragraph(
                "<b>Shutdown Bug:</b> Desktop links blocked with connection error when Flask was stopped (Ctrl+C)",
                table_cell_style,
            ),
            Paragraph(
                "Stopping Flask does not delete HKCU registry keys; launcher blindly routed to offline 127.0.0.1:5000",
                table_cell_style,
            ),
            Paragraph(
                "Added <code>/intercept/health</code> endpoint and 0.3s fail-open <code>is_cris_running()</code> check in <code>cris_launcher.py</code>",
                table_cell_style,
            ),
            Paragraph(
                "Desktop links open directly in Chrome when CRIS is offline; interception resumes when CRIS starts",
                table_cell_style,
            ),
        ],
    ]

    t_issues = Table(issues_data, colWidths=[65, 110, 110, 115, 104])
    t_issues.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), c_navy),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.5, c_border),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, c_light]),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(t_issues)
    story.append(Spacer(1, 10))

    # 7. Summary Answers for Examiners / Viva Questions
    story.append(Paragraph("7. Summary Answers for Project Examiners / Viva Questions", h1_style))

    qas = [
        (
            "1. What was the existing baseline?",
            "A working Flask web app (<code>app/app.py</code>) where users manually submitted URLs or emails to get ML-based risk predictions, PDF reports, and history logs.",
        ),
        (
            "2. Why was interception introduced?",
            "To automate protection. Manual submission required users to suspect links beforehand. Interception catches clicked links before connection establishment.",
        ),
        (
            "3. What are the two interceptors?",
            "(1) Chrome Extension for browser links, and (2) Windows Protocol Handler (<code>cris_launcher.py</code> + HKCU registry) for native desktop software (Word, WhatsApp).",
        ),
        (
            "4. How was the Chrome interceptor installed?",
            "Via Chrome <code>chrome://extensions/</code> → Developer Mode → Load Unpacked → select <code>extension/</code> folder.",
        ),
        (
            "5. How was the Windows interceptor configured?",
            "Executed <code>python register_windows_handler.py</code> to write HKCU registry keys, then selected CRIS in Windows Settings → Apps → Default Apps.",
        ),
        (
            "6. What is caller_hwnd and why is it captured?",
            "<code>caller_hwnd</code> is the Windows Window Handle of the desktop app (e.g. Word) that launched the link. Capturing it allows CRIS to restore window focus back to Word if the user clicks 'Leave'.",
        ),
        (
            "7. What happened when the Flask server was stopped?",
            "Initially, desktop links failed with connection errors because registry keys remained active. We solved this by implementing a 0.3s fail-open health check (<code>is_cris_running()</code> checking <code>/intercept/health</code>) in <code>cris_launcher.py</code> that opens links directly when CRIS is offline.",
        ),
    ]

    for q, a in qas:
        story.append(Paragraph(f"<b>{q}</b>", h2_style))
        story.append(Paragraph(a, body_style))

    story.append(Spacer(1, 6))

    # 8. Current Working State Summary
    story.append(Paragraph("8. Current Working State Summary", h1_style))
    story.append(
        Paragraph(
            "• <b>When CRIS is Running:</b> Chrome external links and native Windows application links (WhatsApp Desktop, Word, Excel) are caught by interceptors, analyzed by Flask, and displayed on the CRIS warning screen with Continue and Leave options.",
            bullet_style,
        )
    )
    story.append(
        Paragraph(
            "• <b>When CRIS is Stopped:</b> Chrome extension and Windows launcher fail open via health checks in under 300ms, allowing normal web browsing without errors.",
            bullet_style,
        )
    )

    doc.build(story, canvasmaker=NumberedCanvas)


if __name__ == "__main__":
    out_pdf = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "CRIS_Interception_Development_Report.pdf"
    )
    build_pdf(out_pdf)
    print(f"Report generated successfully: {out_pdf}")
