"""Technical failure must not be mistaken for a reviewable OCR ambiguity."""
class OCRFatalError(RuntimeError):
    """Model, isolation or engine protocol failure: no workbook is authorized."""
