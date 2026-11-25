import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from automation.collectors.glossary import (  # noqa: E402
    extract_first_sentence,
    load_hub_pages,
    match_hub_pages,
    parse_glossary,
    render_glossary_files,
    write_or_check,
)

FIXTURE_GLOSSARY = """# Platform Glossary

## Language

### 화면 표기

- **생성** — 독립 객체를 만든 작업.
- **등록** — 대상을 기록하는 작업.

### 물리 조직과 접근 범위

**Site**:
최상위 물리 조직 단위(v0.1, [ADR-0004](docs/adr/0004.md)). 두 번째 문장은 생략한다.
_Avoid_: 사업장 — Site로 통일한다.

**Line** (`lineNames`):
실제 생산 라인.

### 로그 지식 허브 명세

**안정 키**:
Revision이 바뀌어도 유지되는 식별자.

### 표준 로그 개발 (log-dev)

**개발 건** (코드 `development_project`):
한 모델의 로그 개발 단위.

#### 검증 설계의 후보 용어 (Candidate)

**ValidationIssue** (Candidate):
검증 중 발견한 관찰 항목.

#### 표준 로그 개발의 기존 용어 (계속)

**근거 위치** (`EvidenceRef`: 파일·줄·해시):
원본 로그의 한 줄을 가리키는 참조(`rule|analysis`).

### 설비 식별 계층

**Model**:
특정 설비사가 만든 설비 기종.

### 공정 범위와 설비 그룹

**StGroup** (`stgroup`):
공정 능력 단위.

### 설비 내부 단위와 설정

**Module / Slot**:
설비 내부의 세부 단위.

### 생산 실행

**Lot**:
생산 단위.

### 제품 라우팅

**PPID**:
공정 경로 ID.

### 플랫폼 구성

- **막힘 카드** (`PermissionBlockedPanel layout="card"`): 막힌 자리를 보여 주는 공용 카드. 두 번째 문장은 생략한다. _Avoid_: 거부 카드.

### 업무 시스템과 협업

**Managed System**:
사내 시스템 하나.

### 분석 조건과 분석 보드

**분석 선택** (차트 선택):
사용자가 고른 값 묶음.

### 메뉴 화면 안 배치

**패널**:
작업 영역을 이루는 조각 하나.

### 조회·드릴·데이터 신뢰

**초안 / 적용** (Draft / Apply, `query.mode: 'apply'`):
여러 조건을 모아 실행하는 조회 방식.

### 설비 시각화(EV)

**EV Occurrence**:
설비 시각화 실행 구간.

### 기능 도메인

**Finding**:
검토와 개선 추적 단위.

## Relationships

- **Site** contains **Line**.

## Example Dialogue

> Example conversation.

## Flagged Ambiguities

- "Reporter" was used like a role. Resolved: in MVP, **Reporter** is the **Actor** who submits VOC.
"""


class GlossaryGeneratorTests(unittest.TestCase):
    def test_parses_both_term_forms_preserves_candidate_and_skips_non_term_sections(self):
        parsed = parse_glossary(FIXTURE_GLOSSARY)
        self.assertEqual(parsed.total_terms, 21)
        self.assertIsNotNone(parsed.relationships_line)
        self.assertIsNotNone(parsed.example_dialogue_line)

        access_terms = parsed.terms_by_section["물리 조직과 접근 범위"]
        self.assertEqual([t.names[0] for t in access_terms], ["Site", "Line"])
        self.assertEqual(access_terms[0].definition, "최상위 물리 조직 단위(v0.1, ADR-0004).")
        self.assertEqual(access_terms[0].avoid, "사업장 — Site로 통일한다.")
        self.assertEqual(access_terms[1].codes, ("lineNames",))

        platform_terms = parsed.terms_by_section["플랫폼 구성"]
        self.assertEqual(platform_terms[0].definition, "막힌 자리를 보여 주는 공용 카드.")
        self.assertEqual(platform_terms[0].avoid, "거부 카드")

        log_terms = parsed.terms_by_section["표준 로그 개발 (log-dev)"]
        self.assertEqual(log_terms[1].subsection, "검증 설계의 후보 용어 (Candidate)")
        self.assertIn("후보", log_terms[1].subsection)
        self.assertEqual(log_terms[2].codes, ("EvidenceRef",))

    def test_rejects_unmapped_language_section(self):
        bad = FIXTURE_GLOSSARY.replace("## Relationships", "### 미등록 절\n\n**UnknownTerm**:\n정의.\n\n## Relationships")
        with self.assertRaisesRegex(ValueError, "Unmapped Language ### section"):
            parse_glossary(bad)

    def test_extract_first_sentence_respects_code_spans_and_abbreviations(self):
        text = "첫 문장(e.g. `a.b`, [문서](docs/01.md))입니다. 두 번째 문장입니다."
        self.assertEqual(extract_first_sentence(text), "첫 문장(e.g. `a.b`, 문서)입니다.")

    def test_ambiguity_definition_and_resolution_are_separate(self):
        term, = parse_glossary(FIXTURE_GLOSSARY).terms_by_section["Flagged Ambiguities"]
        self.assertEqual(term.definition, '"Reporter" was used like a role.')
        self.assertEqual(term.resolution, "Resolved: in MVP, **Reporter** is the **Actor** who submits VOC.")
        rendered = render_glossary_files(parse_glossary(FIXTURE_GLOSSARY), repository="example/platform", revision="a" * 40)
        self.assertIn('| "Reporter" was used like a role. | Resolved: in MVP,', rendered["ambiguities.mdx"])

    def test_links_preserve_code_labels_and_balanced_destinations_and_anchors(self):
        source = """## Language

### 화면 표기

**첫째**:
[설정 `foo.bar`](docs/settings.md)입니다. 다음 문장입니다.

- **둘째** — [이전 문서](docs/example_(archived).md)입니다. 다음 문장입니다.
"""
        terms = parse_glossary(source).terms_by_section["화면 표기"]
        self.assertEqual([(t.line, t.definition) for t in terms], [
            (5, "설정 `foo.bar`입니다."), (8, "이전 문서입니다."),
        ])

    def test_korean_particle_chains_and_attached_compounds(self):
        source = "## Language\n### 플랫폼 구성\n- **플랫폼** — 기반.\n- **Scope** — 범위.\n"
        korean, ascii_term = parse_glossary(source).terms_by_section["플랫폼 구성"]
        # Scope is an ASCII term, but it takes the same Korean particles.
        with tempfile.TemporaryDirectory() as tmp:
            docs = Path(tmp)
            for name, body in {
                "01": "## 플랫폼에서는\n\nScope에서는 설정합니다.",
                "02": "## 플랫폼으로는\n\nScope으로는 조회합니다.",
                "03": "## 플랫폼선택기\n\nScope선택기에서 설정합니다.",
                "04": "## 하위플랫폼\n\n하위Scope에서 설정합니다.",
                "05": "## 플랫폼에서는선택기\n\nScope에서는선택기에서 설정합니다.",
            }.items():
                (docs / f"{name}.mdx").write_text(body, encoding="utf-8")
            pages = load_hub_pages(docs)
            for term in (korean, ascii_term):
                self.assertEqual([page.rel_path for page in match_hub_pages(term, pages)], ["01.mdx", "02.mdx"])

    def test_generic_name_requires_a_dedicated_title_or_heading(self):
        source = "## Language\n### 플랫폼 구성\n- **플랫폼** — 기반.\n"
        term, = parse_glossary(source).terms_by_section["플랫폼 구성"]
        with tempfile.TemporaryDirectory() as tmp:
            docs = Path(tmp)
            sources = {
                "00-description": "---\ntitle: 프로젝트\ndescription: 플랫폼 이슈\n---\n",
                "01-navigation": "## [플랫폼 기반](/docs/platform-foundation/)\n",
                "02-incidental": "이 페이지에서는 현재 플랫폼 릴리스를 참고합니다.\n",
                "03-foundation": "---\ntitle: 플랫폼 기반\n---\n",
                **{f"0{i}-heading": "## **플랫폼** 구성\n" for i in range(4, 9)},
            }
            for name, body in sources.items():
                (docs / f"{name}.mdx").write_text(body, encoding="utf-8")
            pages = match_hub_pages(term, load_hub_pages(docs))
            self.assertEqual([p.rel_path for p in pages], ["03-foundation.mdx", *[f"0{i}-heading.mdx" for i in range(4, 8)]])

    def test_write_refuses_unexpected_files_before_touching_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            for name in ("index.mdx", "map.mdx", ".local"):
                (out / name).write_text(name, encoding="utf-8")
            expected = {"index.mdx": "generated", "new.mdx": "generated"}
            unexpected = ["unexpected file in glossary output: .local", "unexpected file in glossary output: map.mdx"]
            self.assertEqual(write_or_check(expected, out, check=False), unexpected)
            self.assertEqual(write_or_check(expected, out, check=True)[:2], unexpected)
            self.assertEqual({p.name: p.read_text() for p in out.iterdir()}, {
                name: name for name in ("index.mdx", "map.mdx", ".local")
            })

    def test_topic_layout_keeps_identifiers_and_hub_links_distinct(self):
        source = "## Language\n### 플랫폼 구성\n- **Kernel** (`@ap/kernel`) — 기반.\n"
        with tempfile.TemporaryDirectory() as tmp:
            docs = Path(tmp)
            for name, label in (("features", "Finding"), ("getting-started", "시작하기")):
                folder = docs / name
                folder.mkdir()
                (folder / "meta.json").write_text(json.dumps({"title": label}), encoding="utf-8")
                (folder / "index.mdx").write_text("---\ntitle: 개요\n---\n\nKernel 기반.\n", encoding="utf-8")
            files = render_glossary_files(parse_glossary(source), repository="example/platform", revision="a" * 40,
                                          hub_pages=load_hub_pages(docs))
            page = files["platform-architecture.mdx"]
            self.assertNotIn("## 플랫폼 구성", page)
            self.assertIn("| **Kernel**&#10;`@ap/kernel` |", page)
            self.assertIn("[Finding › 개요](/docs/features/) [시작하기 › 개요](/docs/getting-started/)", page)
            self.assertIn("## 물리 조직과 접근 범위", files["access-scope.mdx"])

    def test_hub_mentions_match_whole_words_exclude_glossary_and_cap_at_five(self):
        with tempfile.TemporaryDirectory() as tmp:
            docs = Path(tmp)
            for idx in range(7):
                page = docs / f"sec{idx}/page.mdx"
                page.parent.mkdir(parents=True, exist_ok=True)
                page.write_text(
                    f"---\ntitle: Page {idx}\nstatus: draft\n---\n\nFinding의 흐름과 `lineNames` 확인.\n",
                    encoding="utf-8",
                )
            (docs / "other/sub.mdx").parent.mkdir(parents=True, exist_ok=True)
            (docs / "other/sub.mdx").write_text(
                "---\ntitle: Other\nstatus: draft\n---\n\nFindings와 lineNamesExtra는 부분 일치.\n",
                encoding="utf-8",
            )
            glossary_page = docs / "getting-started/glossary/feature-domain.mdx"
            glossary_page.parent.mkdir(parents=True, exist_ok=True)
            glossary_page.write_text("---\ntitle: Feature\nstatus: reviewed\n---\n\nFinding\n", encoding="utf-8")

            hub_pages = load_hub_pages(docs)
            self.assertFalse(any("getting-started/glossary" in p.rel_path for p in hub_pages))

            parsed = parse_glossary(FIXTURE_GLOSSARY)
            files = render_glossary_files(
                parsed,
                repository="hjung3113/analytics-platform",
                revision="a" * 40,
                hub_pages=hub_pages,
            )
            feature_mdx = files["feature-domain.mdx"]
            self.assertIn("[Page 0](/docs/sec0/page/)", feature_mdx)
            self.assertIn("[Page 4](/docs/sec4/page/)", feature_mdx)
            self.assertNotIn("[Page 5]", feature_mdx)
            self.assertNotIn("[Other]", feature_mdx)

            equip_mdx = files["equipment-process.mdx"]
            self.assertIn("| **Model** | 특정 설비사가 만든 설비 기종. |  | [#L", equip_mdx)
            self.assertTrue(equip_mdx.splitlines()[-1].endswith("|  |"))

            index_mdx = files["index.mdx"]
            self.assertIn("Relationships 원문", index_mdx)
            self.assertIn("Example Dialogue 원문", index_mdx)

            meta = json.loads(files["meta.json"])
            self.assertEqual(meta["title"], "용어집")
            self.assertEqual(len(meta["pages"]), 9)

            out_dir = docs / "getting-started/glossary"
            self.assertEqual(write_or_check(files, out_dir, check=False), [])
            self.assertEqual(write_or_check(files, out_dir, check=True), [])

            (out_dir / "screen-copy.mdx").write_text("tampered", encoding="utf-8")
            self.assertEqual(write_or_check(files, out_dir, check=True), ["glossary drift in screen-copy.mdx"])


if __name__ == "__main__":
    unittest.main()
