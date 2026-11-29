"""Unit tests for tochigi_reiki parser, era converter, and Markdown renderer."""

from __future__ import annotations

import unittest

from tochigi_reiki.era import parse_japanese_date
from tochigi_reiki.markdown import render_law_markdown
from tochigi_reiki.parser import (
    classify_category,
    parse_as_of_date,
    parse_kana_index_links,
    parse_kana_page_entries,
    parse_law_html,
)


class EraDateTests(unittest.TestCase):
    def test_parse_japanese_dates(self) -> None:
        self.assertEqual(parse_japanese_date("令和8年10月1日"), "2026-10-01")
        self.assertEqual(parse_japanese_date("令和元年5月1日"), "2019-05-01")
        self.assertEqual(parse_japanese_date("平成17年3月25日"), "2005-03-25")
        self.assertEqual(parse_japanese_date("昭和48年10月1日"), "1973-10-01")
        self.assertEqual(parse_japanese_date("平成１７年３月２５日"), "2005-03-25")
        self.assertIsNone(parse_japanese_date("不明"))


class IndexParserTests(unittest.TestCase):
    def test_parse_as_of_and_kana_links(self) -> None:
        html = """
        <html><body>
          <p>内容現在 令和8年10月1日</p>
          <a href="r_50_a.html">あ</a>
          <a href="r_50_ka.html">か</a>
          <a href="../reiki_menu.html">menu</a>
        </body></html>
        """
        iso, jp = parse_as_of_date(html)
        self.assertEqual(iso, "2026-10-01")
        self.assertEqual(jp, "令和8年10月1日")
        links = parse_kana_index_links(
            html, "https://pref.tochigi.g-reiki.net/tochigi/reiki_kana/kana_default.html"
        )
        self.assertEqual(
            links,
            [
                "https://pref.tochigi.g-reiki.net/tochigi/reiki_kana/r_50_a.html",
                "https://pref.tochigi.g-reiki.net/tochigi/reiki_kana/r_50_ka.html",
            ],
        )

    def test_parse_kana_entries_and_categories(self) -> None:
        html = """
        <table id="scrollable01"><tbody>
          <tr><td class="indent-list01"><ul><li>■ あ</li></ul></td><td>&nbsp;</td><td>&nbsp;</td></tr>
          <tr>
            <td><a href="../reiki_honbun/e101RG00001415.html">栃木県安全で安心なまちづくり推進条例</a></td>
            <td>◆平成17年3月25日</td>
            <td>条例第8号</td>
          </tr>
          <tr>
            <td><a href="../reiki_honbun/e101RG00000930.html">栃木県営足尾発電所庚申ダム操作規程</a></td>
            <td>◆平成5年3月31日</td>
            <td>公営企業訓令第2号</td>
          </tr>
        </tbody></table>
        """
        entries = parse_kana_page_entries(
            html, "https://pref.tochigi.g-reiki.net/tochigi/reiki_kana/r_50_a.html"
        )
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].law_id, "e101RG00001415")
        self.assertEqual(entries[0].category, "jorei")
        self.assertEqual(entries[0].enactment_date, "2005-03-25")
        self.assertEqual(entries[1].category, "kunrei")
        self.assertEqual(classify_category("規則第65号"), "kisoku")
        self.assertEqual(classify_category("告示第71号"), "kokuji")


class LawMarkdownTests(unittest.TestCase):
    SAMPLE_HTML = """<!DOCTYPE HTML>
    <html lang="ja"><head><title>サンプル条例</title></head><body>
    <div id="primary" class="joubun showhistory"><div id="primaryInner"><div id="primaryInner2">
      <div><div class="eline"><div class="head"><p class="title-irregular"><span class="cm">○サンプル条例</span></p></div></div></div>
      <div><div class="eline"><div class="head"><p class="date"><span class="cm">平成17年3月25日</span></p></div></div></div>
      <div><div class="eline"><div class="head"><p class="number"><span class="cm">栃木県条例第8号</span></p></div></div></div>
      <div><div class="eline"><div class="front"><p class="title"><span class="cm">サンプル条例</span></p></div></div></div>
      <div><div class="eline"><div class="chapter"><p class="num"><span class="num cm">第1章</span>　<span class="cm">総則</span></p></div></div></div>
      <div><div class="eline"><div class="article"><p class="title"><span class="cm">(目的)</span></p><p class="num"><span class="num cm">第1条</span>　<span class="clause"><span class="p cm">この条例は、<ruby>栃木<rt>とちぎ</rt></ruby>の安全を目的とする。</span></span></p></div></div></div>
      <div><div class="eline"><div class="clause"><p class="num"><span class="num cm">2</span>　<span class="p cm">次に掲げる事項を定める。</span></p></div></div></div>
      <div><div class="eline"><div class="item"><p class="num"><span class="num cm">(1)</span>　<span class="p cm">基本方針</span></p></div></div></div>
      <div><div class="eline"><div class="li1"><p class="num"><span class="num cm">ア</span>　<span class="p cm">細目</span></p></div></div></div>
      <div><div class="eline"><p class="revise_record"><span class="cm">(令元条例22・一部改正)</span></p></div></div>
      <div><div class="eline"><div class="table_frame"><table>
        <thead><tr class="fixed-colspec"><td></td><td></td></tr></thead>
        <tr><td><p style="text-align:center;">市町村</p></td><td><p style="text-align:center;">区分</p></td></tr>
        <tr><td rowspan="2"><p>上三川町</p></td><td><p>A区域</p></td></tr>
        <tr><td><p>B区域</p></td></tr>
      </table></div></div></div>
      <div><div class="eline"><p class="s-head"><span class="title cm">附則</span></p></div></div>
      <div><div class="eline"><div class="clause"><p class="p">この条例は、平成17年4月1日から施行する。</p></div></div></div>
      <div><div class="eline"><p class="s-head"><span class="title cm">附則</span><span class="date cm">(令和元年</span><span class="number cm">条例第22号)</span></p></div></div>
      <div><div class="eline"><div class="clause"><p class="p">この条例は、令和2年1月1日から施行する。</p></div></div></div>
      <div><div class="eline"><div class="form_section"><p class="num"><a onClick="fileDownloadAction2('word/sample.rtf');return false;" href="javascript:void(0);">第1号様式(第1条関係)</a></p></div></div></div>
    </div></div></div>
    <div id="secondary">
      <h2 class="heading-lv2A">サンプル条例</h2>
      <p class="datenumber-area">平成17年3月25日　条例第8号</p>
      <p class="datenumber-area"> (令和2年1月1日施行)</p>
      <div id="shoshi-inf"><table>
        <tr><td>◆</td><td>平成17年3月25日</td><td>条例第8号</td></tr>
        <tr><td>◇</td><td>令和元年10月1日</td><td>条例第22号</td></tr>
      </table></div>
    </div>
    </body></html>
    """

    def test_render_markdown_structure_and_determinism(self) -> None:
        url = "https://pref.tochigi.g-reiki.net/tochigi/reiki_honbun/e101RG00000001.html"
        law = parse_law_html(self.SAMPLE_HTML, "e101RG00000001", url)
        md1 = render_law_markdown(law)
        md2 = render_law_markdown(law)
        self.assertEqual(md1, md2)

        # Frontmatter checks (note: as_of_date intentionally excluded per file)
        self.assertIn("id: e101RG00000001", md1)
        self.assertIn("category: jorei", md1)
        self.assertIn("enactment_date: 2005-03-25", md1)
        self.assertIn("enforcement_date: 2020-01-01", md1)
        self.assertNotIn("as_of_date:", md1)
        self.assertIn("number: 条例第22号", md1)

        # Body checks
        self.assertIn("## 第1章　総則", md1)
        self.assertIn("### 第1条(目的)", md1)
        self.assertIn("この条例は、栃木（とちぎ）の安全を目的とする。", md1)
        self.assertIn("2　次に掲げる事項を定める。", md1)
        self.assertIn("- (1) 基本方針", md1)
        self.assertIn("  - ア 細目", md1)
        self.assertNotIn("令元条例22・一部改正", md1)
        self.assertIn("| 市町村 | 区分 |", md1)
        self.assertIn("| 上三川町 | A区域 |", md1)
        self.assertIn("|  | B区域 |", md1)
        self.assertIn("## 附則", md1)
        self.assertIn("### 附則(令和元年条例第22号)", md1)
        self.assertIn("https://pref.tochigi.g-reiki.net/tochigi/reiki_honbun/word/sample.rtf", md1)

    def test_include_revise_records_flag(self) -> None:
        url = "https://pref.tochigi.g-reiki.net/tochigi/reiki_honbun/e101RG00000001.html"
        law = parse_law_html(self.SAMPLE_HTML, "e101RG00000001", url)
        md = render_law_markdown(law, include_revise_records=True)
        self.assertIn("*(令元条例22・一部改正)*", md)


class GitOpsTests(unittest.TestCase):
    def test_commit_snapshot_with_as_of_date(self) -> None:
        import subprocess
        import tempfile
        from pathlib import Path

        from tochigi_reiki.git_ops import (
            commit_snapshot,
            ensure_git_repo,
            stage_snapshot_files,
        )

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self.assertTrue(ensure_git_repo(repo))
            subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)

            law_file = repo / "laws" / "jorei" / "e101RG00000001.md"
            law_file.parent.mkdir(parents=True)
            law_file.write_text("# Sample\n", encoding="utf-8")
            (repo / "metadata.json").write_text("{}\n", encoding="utf-8")

            stage_snapshot_files(repo, ["laws", "metadata.json"])
            commit_hash = commit_snapshot(
                repo,
                as_of_date="2026-10-01",
                as_of_date_jp="令和8年10月1日",
                source_url="https://pref.tochigi.g-reiki.net/tochigi/reiki_menu.html",
                total_laws=1,
            )
            self.assertIsNotNone(commit_hash)

            log = subprocess.run(
                ["git", "log", "-1", "--format=%ai%n%B"],
                cwd=repo,
                text=True,
                capture_output=True,
                check=True,
            ).stdout
            self.assertIn("2026-10-01 00:00:00 +0900", log)
            self.assertIn("Added: 1, Modified: 0, Deleted: 0", log)
            self.assertIn("As-Of: 2026-10-01", log)

            # Second commit with no changes returns None
            self.assertIsNone(
                commit_snapshot(
                    repo,
                    as_of_date="2026-10-01",
                    as_of_date_jp="令和8年10月1日",
                    source_url="https://pref.tochigi.g-reiki.net/tochigi/reiki_menu.html",
                    total_laws=1,
                )
            )


if __name__ == "__main__":
    unittest.main()
