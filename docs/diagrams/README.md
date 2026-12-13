# How buildctl works

The page has five animated walks with captions, optional narration and example
receipts. Rebuild it from the repository root with
`python docs/diagrams/diagrams.py`. Add `--check` to check the generated HTML
against a fresh build.

Record clips on the host with `python docs/diagrams/record_voice.py`. The Pages
workflow copies the MP3 files from `docs/diagrams/voice/` next to the page.
When a clip is missing, the page uses the browser's voice if one is available.
