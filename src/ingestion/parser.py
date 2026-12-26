import json
import tempfile
from pathlib import Path
import opendataloader_pdf

def parse_pdf(data: bytes):
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / 'input.pdf'
        path.write_bytes(data)
        opendataloader_pdf.convert(str(path), output_dir=temp, format=['markdown', 'json'], markdown_page_separator='\n<!-- page %page-number% -->\n', image_output='off', quiet=True)
        markdown_files = list(Path(temp).glob('*.md'))
        json_files = list(Path(temp).glob('*.json'))
        if not markdown_files or not json_files:
            raise ValueError('PDF conversion did not produce Markdown and JSON')
        return markdown_files[0].read_text(encoding='utf-8'), json.loads(json_files[0].read_text(encoding='utf-8'))
