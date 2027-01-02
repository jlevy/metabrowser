import AppKit
import Foundation
import Testing
import WebKit
@testable import ShellCore

/// Layout invariants rendered in a real `WKWebView` against the repository's production
/// stylesheets (`static/styles.css`, `builtin_plugins/github/styles.css`,
/// `builtin_plugins/diff/styles.css`, and `builtin_plugins/event_log/styles.css`, mb-ufsl).
///
/// Chromium-only tests miss WebKit-specific CSS Grid and text-box behavior (such as WebKit
/// collapsing CSS Grid `last baseline` over a nested grid containing `-webkit-box`, mb-1x71).
/// Runs in the serialized WebKit test process (`apps/macos/Makefile`).
@Suite @MainActor struct HeaderLayoutWebKitTests {
    init() { ignoreSIGPIPELikeTheApp() }

    private enum LoadError: Error, CustomStringConvertible {
        case contentProcessTerminated

        var description: String { "WKWebView content process terminated before page load finished" }
    }

    private final class LoadWatcher: NSObject, WKNavigationDelegate {
        var loaded = false
        var failure: Error?

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            loaded = true
        }

        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
            failure = error
        }

        func webView(
            _ webView: WKWebView,
            didFailProvisionalNavigation navigation: WKNavigation!,
            withError error: Error
        ) {
            failure = error
        }

        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
            failure = LoadError.contentProcessTerminated
        }
    }

    private static var repoRoot: URL {
        var root = URL(filePath: #filePath)
        for _ in 0..<5 { root.deleteLastPathComponent() }
        return root
    }

    /// Production stylesheets loaded into WKWebView; `devtools/check_ci.py` enforces parity
    /// with `.github/workflows/macos-app.yml` `push.paths` and `pull_request.paths`.
    private static let productionStylePaths = [
        "src/metabrowser/static/styles.css",
        "src/metabrowser/builtin_plugins/github/styles.css",
        "src/metabrowser/builtin_plugins/diff/styles.css",
        "src/metabrowser/builtin_plugins/event_log/styles.css",
    ]

    private static func productionStyles() throws -> String {
        let root = repoRoot
        return try productionStylePaths
            .map { try String(contentsOf: root.appending(path: $0), encoding: .utf8) }
            .joined(separator: "\n")
    }

    private func load(body: String, width: CGFloat = 960, height: CGFloat = 800) async throws -> WKWebView {
        let styles = try Self.productionStyles()
        let html = """
        <!doctype html>
        <html data-theme="light" data-app-font="system">
        <head>
        <meta charset="utf-8">
        <style>\(styles)</style>
        </head>
        <body style="margin:0;background:var(--bg);color:var(--text);">\(body)</body>
        </html>
        """
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        let webView = WKWebView(
            frame: NSRect(x: 0, y: 0, width: width, height: height),
            configuration: configuration
        )
        let watcher = LoadWatcher()
        webView.navigationDelegate = watcher
        webView.loadHTMLString(html, baseURL: URL(string: "http://127.0.0.1:8411/pull/1287")!)
        let settled = await eventually { watcher.loaded || watcher.failure != nil }
        if let failure = watcher.failure {
            throw failure
        }
        try #require(settled && watcher.loaded)
        withExtendedLifetime(watcher) {}
        return webView
    }

    /// Verifies WebKit CSS layout geometry against static 5-tier header markup (JS DOM row ordering
    /// is verified by Layer 2's browserless, Chrome, and tryscript golden tests): a two-line
    /// PR/Issue/Stack title never overflows `.github-pull-title-row` onto `.github-pull-meta`,
    /// `.github-pull-title-actions` floats at the upper right beside `#number` (mb-1x71, mb-892r), `.github-pull-title-held`
    /// packs a 1-line title at the top of its 2-line hold box, Tier 3 `.github-pull-labels` aligns
    /// `[ Open ]`, `[ Ready to merge ]`, and `.github-pull-label` at the 20 px badge height while
    /// `.github-pull-label-compact` stays 16 px (mb-fj2i), and Tier 4 `.github-pull-branches`
    /// keeps `Browse code` right-aligned without overlapping `.merge-refs` (mb-v5u3).
    @Test func twoLinePullHeaderContainsTitleAndPlacesLabelsBelowOpen() async throws {
        let svg = "<svg viewBox=\"0 0 24 24\" width=\"16\" height=\"16\"><circle cx=\"12\" cy=\"12\" r=\"8\"/></svg>"
        let body = """
        <div class="preview-pane" style="width:760px;">
          <header class="github-pull-header page-header page-reading-column" id="hdr-two">
            <div class="github-pull-title-row">
              <div class="github-pull-title-actions">
                <div class="github-pull-stacks" id="hdr-two-stacks">
                  <details class="github-pull-stack-disclosure" open>
                    <summary class="btn github-pull-stack-trigger" id="hdr-two-stack-trigger">
                      <span class="github-pull-stack-icon">\(svg)</span>
                      <span class="github-pull-stack-position">2/3</span>
                    </summary>
                    <div class="menu github-pull-stack-menu" id="hdr-two-stack-menu">
                      <a class="menu-item github-pull-stack-whole" href="#stack">Stack Overview</a>
                    </div>
                  </details>
                </div>
                <span class="view-header-end">
                  <span class="counterpart">
                    <span class="chip-group counterpart-group">
                      <a class="chip counterpart-open" href="#gh"><span class="counterpart-mark">\(svg)</span></a>
                      <button type="button" class="chip chip-menu-trigger counterpart-more">\(svg)</button>
                    </span>
                  </span>
                </span>
              </div>
              <h1 class="page-heading github-pull-title github-pull-title-with-state">
                <span class="github-pull-state-icon" data-state="open">\(svg)</span>
                <span class="github-pull-number">#1287</span>
                <span class="github-pull-title-text"><span class="title-prefix">feat(setup): </span>add macOS FontWarmup, Makefile fonts-pull, docs, and changelog fragments across header lines</span>
              </h1>
            </div>
            <div class="github-pull-meta page-header-line">
              <span class="github-pull-meta-lead">
                <span class="github-pull-meta-primary">
                  <span class="github-pull-sentence">jlevy wants to merge 2 commits</span>
                  <span class="github-pull-quiet github-pull-ages"> · Opened 9h ago · updated just now</span>
                </span>
              </span>
            </div>
            <div class="github-pull-labels">
              <div class="github-pull-label-list">
                <span class="file-header-badge github-pull-badge github-pull-state" data-state="open">Open</span>
                <span class="file-header-badge github-pull-badge github-pull-readiness github-pull-tone" data-tone="success">Ready to merge</span>
                <span class="github-pull-label" data-color="d73a4a" style="--github-label-r:215;--github-label-g:58;--github-label-b:74;--github-label-h:354;--github-label-s:66;--github-label-l:54">bug</span>
                <span class="github-pull-label" data-color="a2eeef" style="--github-label-r:162;--github-label-g:238;--github-label-b:239;--github-label-h:181;--github-label-s:71;--github-label-l:79">enhancement</span>
              </div>
            </div>
            <div class="github-pull-branches page-header-line">
              <span class="merge-refs">
                <span class="git-ref">feat/header-hierarchy</span>
                <span class="merge-arrow">→</span>
                <span class="git-ref">main</span>
              </span>
              <a class="github-pull-action-link" id="hdr-browse" href="#tree">Browse code</a>
            </div>
          </header>
          <header class="github-pull-header github-pull-title-held page-header page-reading-column" id="hdr-held" style="margin-top:24px;">
            <div class="github-pull-title-row">
              <div class="github-pull-title-actions">
                <div class="github-pull-stacks" hidden></div>
                <span class="view-header-end">
                  <span class="counterpart">
                    <span class="chip-group counterpart-group">
                      <a class="chip counterpart-open" href="#gh"><span class="counterpart-mark">\(svg)</span></a>
                    </span>
                  </span>
                </span>
              </div>
              <h1 class="page-heading github-pull-title github-pull-title-with-state">
                <span class="github-pull-state-icon" data-state="open">\(svg)</span>
                <span class="github-pull-number">#42</span>
                <span class="github-pull-title-text">Short held title</span>
              </h1>
            </div>
          </header>
          <div style="margin-top:12px;">
            <span class="github-pull-label github-pull-label-compact" id="lbl-compact">bug</span>
          </div>
        </div>
        """
        let webView = try await load(body: body, width: 820, height: 700)
        let raw = try await webView.evaluateJavaScript("""
        (() => {
          const rect = (sel) => {
            const r = document.querySelector(sel).getBoundingClientRect();
            return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, height: r.height, mid: r.top + r.height / 2 };
          };
          return JSON.stringify({
            row: rect('#hdr-two .github-pull-title-row'),
            title: rect('#hdr-two .github-pull-title'),
            num: rect('#hdr-two .github-pull-number'),
            stackTrigger: rect('#hdr-two-stack-trigger'),
            stackMenu: rect('#hdr-two-stack-menu'),
            stackIcon: rect('#hdr-two-stack-trigger svg'),
            counterpartGroup: rect('#hdr-two .counterpart-group'),
            end: rect('#hdr-two .github-pull-title-actions > .view-header-end'),
            meta: rect('#hdr-two .github-pull-meta'),
            labels: rect('#hdr-two .github-pull-labels'),
            branches: rect('#hdr-two .github-pull-branches'),
            refs: rect('#hdr-two .merge-refs'),
            browse: rect('#hdr-browse'),
            stateBadge: rect('#hdr-two .github-pull-state'),
            readinessBadge: rect('#hdr-two .github-pull-readiness'),
            labelChip: rect('#hdr-two .github-pull-label'),
            compactChip: rect('#lbl-compact'),
            heldRow: rect('#hdr-held .github-pull-title-row'),
            heldNum: rect('#hdr-held .github-pull-number'),
            heldEnd: rect('#hdr-held .github-pull-title-actions > .view-header-end'),
          });
        })()
        """) as? String
        struct Rect: Decodable { let left, right, top, bottom, height, mid: Double }
        struct HeaderReport: Decodable {
            let row, title, num, stackTrigger, stackMenu, stackIcon, counterpartGroup, end, meta, labels, branches, refs, browse: Rect
            let stateBadge, readinessBadge, labelChip, compactChip: Rect
            let heldRow, heldNum, heldEnd: Rect
        }
        let m = try JSONDecoder().decode(HeaderReport.self, from: #require(raw?.data(using: .utf8)))

        // Title actually wrapped to 2 lines (~60 px) and row encloses all of it.
        #expect(m.title.height >= 50)
        #expect(m.title.bottom <= m.row.bottom + 0.5)
        // Tier 2 author+ages row sits cleanly below title with zero overlap.
        #expect(m.meta.top >= m.title.bottom + 4)
        // Upper-right #1287, Stack button, and View on GitHub stay anchored to line 1 on wrapped 2-line titles (`mb-2zu1`, `mb-wzpf`).
        #expect(m.num.bottom <= m.title.top + m.title.height / 2 + 2.0)
        #expect(abs(m.end.mid - m.num.mid) <= 2.0)
        #expect(abs(m.stackTrigger.height - m.counterpartGroup.height) <= 0.5)
        #expect(abs(m.stackTrigger.mid - m.counterpartGroup.mid) <= 1.0)
        #expect(abs(m.stackIcon.right - m.stackIcon.left - 16.0) <= 0.5)
        #expect(m.counterpartGroup.left >= m.stackTrigger.right + 6.0)
        // Open stack menu anchors ~4 px below line 1's trigger even on 2-line wrapped titles (mb-wzpf).
        let stackMenuGap = m.stackMenu.top - m.stackTrigger.bottom
        #expect(stackMenuGap >= 2.0 && stackMenuGap <= 8.0)
        // Held 1-line title packs at top of its 60 px row with upper-right #42 and View on GitHub.
        #expect(m.heldRow.height >= 58)
        #expect(m.heldNum.bottom <= m.heldRow.top + m.heldRow.height / 2 + 2.0)
        #expect(abs(m.heldEnd.mid - m.heldNum.mid) <= 2.0)
        // Tier 3 unified badges & labels sit below Tier 2 at uniform 20 px height; compact = 16 px.
        #expect(m.labels.top >= m.meta.bottom + 4)
        #expect(abs(m.readinessBadge.height - m.stateBadge.height) <= 0.5)
        #expect(abs(m.labelChip.height - m.stateBadge.height) <= 0.5)
        #expect(abs(m.compactChip.height - 16.0) <= 0.5)
        // Tier 4 branches sit below Tier 3 with Browse code right-aligned and non-overlapping.
        #expect(m.branches.top >= m.labels.bottom + 4)
        #expect(m.browse.left >= m.refs.right + 4)
        #expect(abs(m.browse.right - m.branches.right) <= 1.0)
    }

    /// Wrapped `.btn` / Guided Review pager buttons and `.btn.event-log-show` / `.event-log-more`
    /// strictly enclose their text, nested Guided Review `.diff-toolbar` controls align flush with
    /// `.diff-file` cards with zero toolbar padding (mb-buex), and 3–5 digit diff line numbers
    /// keep >= 7 px clear across Unified (cols 1 & 2), Split, and Current modes (mb-3fot).
    @Test func wrappedButtonsGuideToolbarAndDiffGutterHoldInWebKit() async throws {
        let chevron = "<svg class=\"github-pull-guide-arrow-glyph\" viewBox=\"0 0 24 24\" width=\"14\" height=\"14\"><path d=\"M9 6l6 6-6 6\"/></svg>"
        let body = """
        <div style="width:280px;padding:12px;">
          <button type="button" class="btn" id="wrap-btn" style="max-width:180px;">Retry loading this pull request comparison</button>
          <button type="button" class="btn event-log-show" id="ev-show">Show in timeline</button>
          <button type="button" class="btn event-log-more" id="ev-more"><span class="event-log-more-label">Show more (12 left)</span></button>
          <div class="github-pull-guide-pager">
            <button type="button" class="btn github-pull-guide-pager-previous" id="wrap-prev">\(chevron)<span class="github-pull-guide-arrow-label">Step 1: Key decision: self-centered SVG viewBoxes and catalog alignment gate</span></button>
            <button type="button" class="btn github-pull-guide-pager-next" id="wrap-next"><span class="github-pull-guide-arrow-label">Step 3: Changes: plugin alignment and issue-page.js header row fix</span>\(chevron)</button>
          </div>
        </div>
        <section class="page-card github-pull-card github-pull-guide-card" style="width:680px;margin:12px;">
          <div class="metabrowser-diff-host github-pull-guide-references">
            <div class="diff-toolbar" id="guide-tb">
              <div class="diff-toolbar-end diff-show-control" id="guide-tb-end">
                <span class="chip-group" data-select="one"><button type="button" class="chip" aria-checked="true">Diff</button><button type="button" class="chip" aria-checked="false">Full</button></span>
              </div>
            </div>
            <section class="diff-file github-pull-guide-reference" id="guide-ref">
              <div class="diff-file-body">
                <div class="diff-hunk diff-hunk-unified">
                  <div class="diff-line diff-line-add"><span class="diff-line-number" id="d3">615</span><span class="diff-line-number" id="d3-c2">615</span><span class="diff-line-marker">+</span><span class="diff-line-text">three digits</span></div>
                  <div class="diff-line diff-line-del"><span class="diff-line-number" id="d4">9909</span><span class="diff-line-number" id="d4-c2">9909</span><span class="diff-line-marker">-</span><span class="diff-line-text">four digits</span></div>
                </div>
                <div class="diff-hunk diff-hunk-unified" style="--diff-line-number-digits: 5;">
                  <div class="diff-line diff-line-del"><span class="diff-line-number" id="d5">10480</span><span class="diff-line-number" id="d5-c2">10578</span><span class="diff-line-marker">-</span><span class="diff-line-text">five digits</span></div>
                </div>
                <div class="diff-hunk diff-hunk-split" style="--diff-line-number-digits: 5;">
                  <div class="diff-split-row">
                    <div class="diff-split-side diff-split-old diff-line-del"><span class="diff-line-number" id="ds4">9909</span><span class="diff-line-marker">-</span><span class="diff-line-text">split old</span></div>
                    <div class="diff-split-side diff-split-new diff-line-add"><span class="diff-line-number" id="ds5">10480</span><span class="diff-line-marker">+</span><span class="diff-line-text">split new</span></div>
                  </div>
                </div>
                <div class="diff-hunk diff-hunk-current" style="--diff-line-number-digits: 5;">
                  <div class="diff-line diff-line-add"><span class="diff-line-number" id="dc5">10578</span><span class="diff-line-marker">+</span><span class="diff-line-text">current five</span></div>
                </div>
              </div>
            </section>
          </div>
        </section>
        """
        let webView = try await load(body: body, width: 760, height: 800)
        let raw = try await webView.evaluateJavaScript("""
        (() => {
          const checkBtn = (id) => {
            const el = document.getElementById(id);
            const br = el.getBoundingClientRect();
            const range = document.createRange();
            range.selectNodeContents(el);
            const cr = range.getBoundingClientRect();
            return {
              h: br.height,
              topOverflow: br.top - cr.top,
              botOverflow: cr.bottom - br.bottom,
              leftOverflow: br.left - cr.left,
              rightOverflow: cr.right - br.right,
            };
          };
          const checkGutter = (id, wantBorder) => {
            const cell = document.getElementById(id);
            const br = cell.getBoundingClientRect();
            const bw = parseFloat(getComputedStyle(cell).borderLeftWidth);
            const range = document.createRange();
            range.selectNodeContents(cell);
            const tr = range.getBoundingClientRect();
            return {
              wantBorder,
              bw,
              leftClear: tr.left - (br.left + bw),
              rightClear: br.right - tr.right,
            };
          };
          const tbEl = document.getElementById('guide-tb');
          const tbCs = getComputedStyle(tbEl);
          const tbEnd = document.getElementById('guide-tb-end').getBoundingClientRect();
          const ref = document.getElementById('guide-ref').getBoundingClientRect();
          return JSON.stringify({
            wrappedBtns: [checkBtn('wrap-btn'), checkBtn('wrap-prev'), checkBtn('wrap-next')],
            singleBtns: [checkBtn('ev-show'), checkBtn('ev-more')],
            toolbarPaddingLeft: parseFloat(tbCs.paddingLeft),
            toolbarPaddingRight: parseFloat(tbCs.paddingRight),
            toolbarControlsRightDelta: Math.abs(tbEnd.right - ref.right),
            gutters: [
              checkGutter('d3', 3),
              checkGutter('d4', 3),
              checkGutter('d5', 3),
              checkGutter('d3-c2', 0),
              checkGutter('d4-c2', 0),
              checkGutter('d5-c2', 0),
              checkGutter('ds4', 3),
              checkGutter('ds5', 3),
              checkGutter('dc5', 3),
            ],
          });
        })()
        """) as? String
        struct Report: Decodable {
            struct Btn: Decodable { let h, topOverflow, botOverflow, leftOverflow, rightOverflow: Double }
            struct Gutter: Decodable { let wantBorder, bw, leftClear, rightClear: Double }
            let wrappedBtns: [Btn]
            let singleBtns: [Btn]
            let toolbarPaddingLeft: Double
            let toolbarPaddingRight: Double
            let toolbarControlsRightDelta: Double
            let gutters: [Gutter]
        }
        let report = try JSONDecoder().decode(Report.self, from: #require(raw?.data(using: .utf8)))
        for btn in report.wrappedBtns {
            #expect(btn.h > 26)
            #expect(btn.topOverflow <= 0.5)
            #expect(btn.botOverflow <= 0.5)
            #expect(btn.leftOverflow <= 0.5)
            #expect(btn.rightOverflow <= 0.5)
        }
        for btn in report.singleBtns {
            #expect(abs(btn.h - 26.0) <= 0.5)
            #expect(btn.topOverflow <= 0.5)
            #expect(btn.botOverflow <= 0.5)
            #expect(btn.leftOverflow <= 0.5)
            #expect(btn.rightOverflow <= 0.5)
        }
        #expect(report.toolbarPaddingLeft == 0.0)
        #expect(report.toolbarPaddingRight == 0.0)
        #expect(report.toolbarControlsRightDelta <= 1.0)
        for gutter in report.gutters {
            #expect(gutter.bw == gutter.wantBorder)
            #expect(gutter.leftClear >= 7.0)
            #expect(gutter.rightClear >= 7.0)
        }
    }

    /// In WebKit, `overflow-y: auto; scrollbar-gutter: stable;` falls back to macOS OS scroller
    /// metrics (17 px classic / 0 px overlay) whenever a scroller does not overflow, ignoring
    /// `*::-webkit-scrollbar` until overflow starts. Verifies that `.tree-content`, `.preview-pane`,
    /// and `.network-status-body` hold their exact unified custom scrollbar gutter
    /// (`--scrollbar-width`) across non-overflowing -> overflowing -> non-overflowing
    /// transitions, and that Files nav tracked/ignored byte totals align flush with folder and file
    /// row sizes below at narrow, default, and wide widths in flat and grouped layouts (mb-o81f).
    @Test func filesNavTotalsAlignWithTreeRowsAcrossOverflowAndPrimaryPanesKeepStableGutterInWebKit()
        async throws
    {
        let body = """
        <div style="display:flex;gap:12px;align-items:flex-start;">
          <div class="tree-pane" id="probe-pane" style="width:300px;height:260px;">
            <div class="nav-metadata-band" id="nav-metadata-files">
              <div class="tree-summary tree-summary-split nav-metadata">
                <span class="tree-summary-line">
                  <span class="tree-summary-tracked"><strong class="summary-number">12</strong> files</span>
                  <span class="tree-summary-bytes"><span class="size">1.4 MB</span></span>
                </span>
                <span class="tree-summary-ignored">
                  <span><strong class="summary-number">4</strong> ignored</span>
                  <span class="tree-summary-bytes"><span class="size">89.2 KB</span></span>
                </span>
              </div>
            </div>
            <div class="tree-content" id="probe-tree">
              <div id="tab-files"></div>
            </div>
          </div>
          <div class="preview-pane" id="probe-preview" style="width:260px;height:180px;flex:none;">
            <div id="probe-preview-inner" style="flex:none;"></div>
          </div>
          <div class="network-status-body" id="probe-net" style="width:260px;height:180px;flex:none;">
            <div id="probe-net-inner" style="flex:none;"></div>
          </div>
        </div>
        """
        let webView = try await load(body: body, width: 1120, height: 600)
        let raw = try await webView.evaluateJavaScript("""
        (() => {
          const rootStyle = getComputedStyle(document.documentElement);
          const expectedWidth = parseFloat(rootStyle.getPropertyValue('--scrollbar-width'));
          const gutterOf = (el) => {
            const cs = getComputedStyle(el);
            return Math.round(
              (el.offsetWidth - el.clientWidth
                - parseFloat(cs.borderLeftWidth)
                - parseFloat(cs.borderRightWidth)) * 100
            ) / 100;
          };
          const pane = document.getElementById('probe-pane');
          const tree = document.getElementById('probe-tree');
          const tab = document.getElementById('tab-files');
          const preview = document.getElementById('probe-preview');
          const previewInner = document.getElementById('probe-preview-inner');
          const net = document.getElementById('probe-net');
          const netInner = document.getElementById('probe-net-inner');

          const treeChecks = [];
          for (const width of [180, 300, 500]) {
            pane.style.width = `${width}px`;
            for (const step of [
              { label: 'flat-idle', grouped: false, count: 2, expectOverflow: false },
              { label: 'flat-overflow', grouped: false, count: 30, expectOverflow: true },
              { label: 'flat-return-idle', grouped: false, count: 2, expectOverflow: false },
              { label: 'grouped-idle', grouped: true, count: 2, expectOverflow: false },
              { label: 'grouped-overflow', grouped: true, count: 30, expectOverflow: true },
            ]) {
              const rows = Array.from({ length: step.count }, (_, i) =>
                i === 0
                  ? '<div class="tree-item tree-folder expanded"><span class="tree-toggle"></span><span class="tree-item-name">src</span><span class="tree-item-age-inline">2m</span><span class="size tree-item-size">1.2 MB</span></div>'
                  : `<div class="tree-item tree-file"><span class="tree-item-icon"></span><span class="tree-item-name">file-${i}.py</span><span class="tree-item-age-inline"><span class="tree-item-age">2m</span><span class="tree-item-activity"></span></span><span class="size tree-item-size">12.3 KB</span></div>`
              ).join('');
              tab.innerHTML = step.grouped
                ? `<section class="tree-section"><div class="tree-section-heading"><span class="tree-section-label">Python</span><span class="heading-tally">12</span></div><div class="tree-root" style="--tree-depth:1">${rows}</div></section>`
                : `<div class="tree-root" style="--tree-depth:1">${rows}</div>`;
              tree.offsetHeight;
              const trackedRight = document.querySelector('.tree-summary-line > :last-child').getBoundingClientRect().right;
              const ignoredRight = document.querySelector('.tree-summary-ignored > .tree-summary-bytes').getBoundingClientRect().right;
              const folderRight = tab.querySelector('.tree-folder .tree-item-size').getBoundingClientRect().right;
              const fileRight = tab.querySelector('.tree-file .tree-item-size').getBoundingClientRect().right;
              treeChecks.push({
                label: `${width}px:${step.label}`,
                overflows: tree.scrollHeight > tree.clientHeight,
                expectOverflow: step.expectOverflow,
                gutter: gutterOf(tree),
                trackedVsFolder: Math.abs(trackedRight - folderRight),
                trackedVsFile: Math.abs(trackedRight - fileRight),
                ignoredVsFile: Math.abs(ignoredRight - fileRight),
              });
            }
          }

          const paneChecks = [];
          for (const [name, el, inner, expected] of [
            ['preview', preview, previewInner, expectedWidth],
            ['network-status', net, netInner, expectedWidth],
          ]) {
            for (const [state, height, expectOverflow] of [
              ['idle', 40, false],
              ['overflow', 500, true],
              ['return-idle', 40, false],
            ]) {
              inner.style.height = `${height}px`;
              el.offsetHeight;
              paneChecks.push({
                label: `${name}:${state}`,
                overflows: el.scrollHeight > el.clientHeight,
                expectOverflow,
                gutter: gutterOf(el),
                expected,
              });
            }
          }

          return JSON.stringify({ expectedWidth, treeChecks, paneChecks });
        })()
        """) as? String
        struct Report: Decodable {
            struct TreeCheck: Decodable {
                let label: String
                let overflows: Bool
                let expectOverflow: Bool
                let gutter: Double
                let trackedVsFolder: Double
                let trackedVsFile: Double
                let ignoredVsFile: Double
            }
            struct PaneCheck: Decodable {
                let label: String
                let overflows: Bool
                let expectOverflow: Bool
                let gutter: Double
                let expected: Double
            }
            let expectedWidth: Double
            let treeChecks: [TreeCheck]
            let paneChecks: [PaneCheck]
        }
        let report = try JSONDecoder().decode(Report.self, from: #require(raw?.data(using: .utf8)))
        #expect(report.expectedWidth > 0 && report.expectedWidth != 11.0 && report.expectedWidth < 13.0)
        for check in report.treeChecks {
            #expect(check.overflows == check.expectOverflow, "\(check.label)")
            #expect(abs(check.gutter - report.expectedWidth) <= 0.5, "\(check.label) gutter=\(check.gutter)")
            #expect(check.trackedVsFolder <= 0.5, "\(check.label) trackedVsFolder=\(check.trackedVsFolder)")
            #expect(check.trackedVsFile <= 0.5, "\(check.label) trackedVsFile=\(check.trackedVsFile)")
            #expect(check.ignoredVsFile <= 0.5, "\(check.label) ignoredVsFile=\(check.ignoredVsFile)")
        }
        for check in report.paneChecks {
            #expect(check.overflows == check.expectOverflow, "\(check.label)")
            #expect(abs(check.gutter - check.expected) <= 0.5, "\(check.label) gutter=\(check.gutter)")
        }
    }
}
