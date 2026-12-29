import AppKit
import Foundation
import Testing
import WebKit
@testable import ShellCore

/// Layout invariants rendered in a real `WKWebView` against the repository's production
/// stylesheets (`static/styles.css`, `builtin_plugins/github/styles.css`, and
/// `builtin_plugins/diff/styles.css`, mb-ufsl).
///
/// Chromium-only tests miss WebKit-specific CSS Grid and text-box behavior (such as WebKit
/// collapsing CSS Grid `last baseline` over a nested grid containing `-webkit-box`, mb-1x71).
/// Runs in the serialized WebKit test process (`apps/macos/Makefile`).
@Suite @MainActor struct HeaderLayoutWebKitTests {
    init() { ignoreSIGPIPELikeTheApp() }

    private final class LoadWatcher: NSObject, WKNavigationDelegate {
        var loaded = false
        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { loaded = true }
    }

    private static var repoRoot: URL {
        var root = URL(filePath: #filePath)
        for _ in 0..<5 { root.deleteLastPathComponent() }
        return root
    }

    private static func productionStyles() throws -> String {
        let root = repoRoot
        let paths = [
            "src/metabrowser/static/styles.css",
            "src/metabrowser/builtin_plugins/github/styles.css",
            "src/metabrowser/builtin_plugins/diff/styles.css",
        ]
        return try paths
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
        #expect(await eventually { watcher.loaded })
        withExtendedLifetime(watcher) {}
        return webView
    }

    /// A two-line PR/Issue/Stack title never overflows `.github-pull-title-row` onto
    /// `.github-pull-opened`, keeps `.view-header-end` aligned on line 2 beside `#number`
    /// (mb-1x71), and places 20 px `.github-pull-label` badges directly below `[ Open ]`
    /// before the author row (mb-fj2i).
    @Test func twoLinePullHeaderContainsTitleAndPlacesLabelsBelowOpen() async throws {
        let svg = "<svg viewBox=\"0 0 24 24\" width=\"16\" height=\"16\"><circle cx=\"12\" cy=\"12\" r=\"8\"/></svg>"
        let body = """
        <div class="preview-pane" style="width:760px;">
          <header class="github-pull-header page-header page-reading-column">
            <div class="github-pull-title-row">
              <h1 class="page-heading github-pull-title github-pull-title-with-state">
                <span class="github-pull-state-icon" data-state="open">\(svg)</span>
                <span class="github-pull-title-text"><span class="title-prefix">feat(setup): </span>add macOS FontWarmup, Makefile fonts-pull, docs, and changelog fragments</span>
                <span class="github-pull-number">#1287</span>
              </h1>
              <span class="view-header-end">
                <span class="counterpart">
                  <span class="chip-group counterpart-group">
                    <a class="chip counterpart-open" href="#gh"><span class="counterpart-mark">\(svg)</span></a>
                    <button type="button" class="chip chip-menu-trigger counterpart-more">\(svg)</button>
                  </span>
                </span>
              </span>
            </div>
            <div class="github-pull-opened page-header-line inline-text-row">
              <span class="github-pull-state-slot"><span class="file-header-badge github-pull-badge github-pull-state" data-state="open">Open</span></span>
              <span class="github-pull-readiness-slot"><span class="file-header-badge github-pull-badge github-pull-readiness github-pull-tone" data-tone="success">Ready to merge</span></span>
              <span class="github-pull-quiet inline-text-anchor">Opened 9h ago · updated just now</span>
            </div>
            <div class="github-pull-labels">
              <div class="github-pull-label-list">
                <span class="github-pull-label" data-color="d73a4a" style="--github-label-r:215;--github-label-g:58;--github-label-b:74;--github-label-h:354;--github-label-s:66;--github-label-l:54">bug</span>
                <span class="github-pull-label" data-color="a2eeef" style="--github-label-r:162;--github-label-g:238;--github-label-b:239;--github-label-h:181;--github-label-s:71;--github-label-l:79">enhancement</span>
              </div>
            </div>
            <div class="github-pull-meta page-header-line"><span class="github-pull-meta-lead">jlevy wants to merge 2 commits</span></div>
          </header>
        </div>
        """
        let webView = try await load(body: body, width: 820, height: 600)
        let raw = try await webView.evaluateJavaScript("""
        (() => {
          const rect = (sel) => {
            const r = document.querySelector(sel).getBoundingClientRect();
            return { top: r.top, bottom: r.bottom, height: r.height, mid: r.top + r.height / 2 };
          };
          return JSON.stringify({
            row: rect('.github-pull-title-row'),
            title: rect('.github-pull-title'),
            num: rect('.github-pull-number'),
            end: rect('.github-pull-title-row > .view-header-end'),
            opened: rect('.github-pull-opened'),
            labels: rect('.github-pull-labels'),
            meta: rect('.github-pull-meta'),
            stateBadge: rect('.github-pull-state'),
            labelChip: rect('.github-pull-label'),
          });
        })()
        """) as? String
        let data = try #require(raw?.data(using: .utf8))
        let metrics = try JSONDecoder().decode([String: [String: Double]].self, from: data)
        let row = try #require(metrics["row"])
        let title = try #require(metrics["title"])
        let num = try #require(metrics["num"])
        let end = try #require(metrics["end"])
        let opened = try #require(metrics["opened"])
        let labels = try #require(metrics["labels"])
        let meta = try #require(metrics["meta"])
        let stateBadge = try #require(metrics["stateBadge"])
        let labelChip = try #require(metrics["labelChip"])

        // Title actually wrapped to 2 lines (~60 px) and row encloses all of it.
        #expect(title["height"]! >= 50)
        #expect(title["bottom"]! <= row["bottom"]! + 0.5)
        // Badges row sits cleanly below title with zero overlap.
        #expect(opened["top"]! >= title["bottom"]! + 4)
        // View on GitHub sits on line 2 beside #1287, never stranded on line 1.
        #expect(abs(end["mid"]! - num["mid"]!) <= 2.0)
        // Labels sit directly below [ Open ] before author meta and match badge height.
        #expect(labels["top"]! >= opened["bottom"]! + 4)
        #expect(meta["top"]! >= labels["bottom"]! + 4)
        #expect(abs(labelChip["height"]! - stateBadge["height"]!) <= 0.5)
    }

    /// Wrapped `.btn` / Guided Review pager buttons strictly enclose their wrapped text,
    /// nested Guided Review diff toolbars align flush with `.diff-file` cards (mb-buex),
    /// and 3–5 digit diff line numbers keep >= 7 px clear of the 3 px add/del bar (mb-3fot).
    @Test func wrappedButtonsGuideToolbarAndDiffGutterHoldInWebKit() async throws {
        let chevron = "<svg class=\"github-pull-guide-arrow-glyph\" viewBox=\"0 0 24 24\" width=\"14\" height=\"14\"><path d=\"M9 6l6 6-6 6\"/></svg>"
        let body = """
        <div style="width:280px;padding:12px;">
          <button type="button" class="btn" id="wrap-btn" style="max-width:180px;">Retry loading this pull request comparison</button>
          <div class="github-pull-guide-pager">
            <button type="button" class="btn github-pull-guide-pager-previous" id="wrap-prev">\(chevron)<span class="github-pull-guide-arrow-label">Step 1: Key decision: self-centered SVG viewBoxes and catalog alignment gate</span></button>
            <button type="button" class="btn github-pull-guide-pager-next" id="wrap-next"><span class="github-pull-guide-arrow-label">Step 3: Changes: plugin alignment and issue-page.js header row fix</span>\(chevron)</button>
          </div>
        </div>
        <section class="page-card github-pull-card github-pull-guide-card" style="width:680px;margin:12px;">
          <div class="metabrowser-diff-host github-pull-guide-references">
            <div class="diff-toolbar" id="guide-tb"><span class="chip-group" data-select="one"><button type="button" class="chip" aria-checked="true">Diff</button><button type="button" class="chip" aria-checked="false">Full</button></span></div>
            <section class="diff-file github-pull-guide-reference" id="guide-ref">
              <div class="diff-file-body">
                <div class="diff-hunk diff-hunk-unified">
                  <div class="diff-line diff-line-add"><span class="diff-line-number" id="d3">615</span><span class="diff-line-number">615</span><span class="diff-line-marker">+</span><span class="diff-line-text">three digits</span></div>
                  <div class="diff-line diff-line-del"><span class="diff-line-number" id="d4">9909</span><span class="diff-line-number">9909</span><span class="diff-line-marker">-</span><span class="diff-line-text">four digits</span></div>
                </div>
                <div class="diff-hunk diff-hunk-unified" style="--diff-line-number-digits: 5;">
                  <div class="diff-line diff-line-del"><span class="diff-line-number" id="d5">10480</span><span class="diff-line-number">10578</span><span class="diff-line-marker">-</span><span class="diff-line-text">five digits</span></div>
                </div>
              </div>
            </section>
          </div>
        </section>
        """
        let webView = try await load(body: body, width: 760, height: 700)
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
          const checkGutter = (id) => {
            const cell = document.getElementById(id);
            const br = cell.getBoundingClientRect();
            const bw = parseFloat(getComputedStyle(cell).borderLeftWidth);
            const range = document.createRange();
            range.selectNodeContents(cell);
            const tr = range.getBoundingClientRect();
            return {
              bw,
              leftClear: tr.left - (br.left + bw),
              rightClear: br.right - tr.right,
            };
          };
          const tb = document.getElementById('guide-tb').getBoundingClientRect();
          const ref = document.getElementById('guide-ref').getBoundingClientRect();
          return JSON.stringify({
            btns: [checkBtn('wrap-btn'), checkBtn('wrap-prev'), checkBtn('wrap-next')],
            toolbarRightDelta: Math.abs(tb.right - ref.right),
            gutters: [checkGutter('d3'), checkGutter('d4'), checkGutter('d5')],
          });
        })()
        """) as? String
        struct Report: Decodable {
            struct Btn: Decodable { let h, topOverflow, botOverflow, leftOverflow, rightOverflow: Double }
            struct Gutter: Decodable { let bw, leftClear, rightClear: Double }
            let btns: [Btn]
            let toolbarRightDelta: Double
            let gutters: [Gutter]
        }
        let report = try JSONDecoder().decode(Report.self, from: #require(raw?.data(using: .utf8)))
        for btn in report.btns {
            #expect(btn.h > 26)
            #expect(btn.topOverflow <= 0.5)
            #expect(btn.botOverflow <= 0.5)
            #expect(btn.leftOverflow <= 0.5)
            #expect(btn.rightOverflow <= 0.5)
        }
        #expect(report.toolbarRightDelta <= 1.0)
        for gutter in report.gutters {
            #expect(gutter.bw == 3.0)
            #expect(gutter.leftClear >= 7.0)
            #expect(gutter.rightClear >= 7.0)
        }
    }
}
