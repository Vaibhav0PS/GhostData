import glob
import PyPDF2

pdf_files = glob.glob('dataset/evidence/**/*.pdf', recursive=True)
print(f"Found {len(pdf_files)} PDF files:")

for pdf_path in pdf_files:
    print(f"\n================ {pdf_path} ================")
    try:
        reader = PyPDF2.PdfReader(pdf_path)
        print(f"Num pages: {len(reader.pages)}")
        for idx, page in enumerate(reader.pages):
            text = page.extract_text()
            print(f"--- Page {idx+1} ---")
            print(text[:500] if len(text) > 500 else text)
    except Exception as e:
        print(f"Error reading {pdf_path}: {e}")
