"""OCR screenshot extraction. Facts are read from pixels, never from evidence IDs."""
from __future__ import annotations
import hashlib
import json
import re
from pathlib import Path
from .base import BaseExtractor, EvidenceRecord, system_for_resource

RESOURCE = re.compile(r'(?<![a-z_])(?:account|search|support|analytics|export|marketing|audit_record|data_flow|backup|tombstone)_[0-9]+')
EMAIL = re.compile(r'[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
USER = re.compile(r'\buser_[0-9]+\b')
PHONE = re.compile(r'\+\d[\d ()-]{7,}\d')


class ScreenshotExtractor(BaseExtractor):
    _engine = None
    VERSION = 'rapidocr-3.10-layout-v1'

    def _tokens(self, path):
        content = Path(path).read_bytes()
        key = hashlib.sha256(self.VERSION.encode() + content).hexdigest()
        cache = Path(__file__).resolve().parents[1] / 'cache/ocr' / (key + '.json')
        if cache.exists():
            return json.loads(cache.read_text(encoding='utf-8'))
        from rapidocr import RapidOCR
        if self.__class__._engine is None:
            self.__class__._engine = RapidOCR(params={'Global.log_level':'error'})
        result = self.__class__._engine(path)
        rows = [] if result.txts is None else [
            dict(text=t, box=b.tolist(), score=float(s))
            for t,b,s in zip(result.txts, result.boxes, result.scores)]
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')
        return rows

    def extract(self, file_id, file_path, origin, captured_at, full_path):
        base = dict(file_id=file_id, file_path=file_path, source_origin=origin,
                    extractor_format='SCREENSHOT', manifest_captured_at=captured_at,
                    snapshot_captured_at=captured_at)
        try:
            tokens = self._tokens(full_path)
        except Exception as exc:
            return [EvidenceRecord(**base, parser_errors=['OCR failed: ' + type(exc).__name__])]
        if not tokens:
            return [EvidenceRecord(**base, parser_errors=['No readable screenshot text'])]
        def x(t): return min(p[0] for p in t['box'])
        def y(t): return sum(p[1] for p in t['box']) / 4
        content = [t for t in tokens if x(t)>225 and t['score']>=0.65]
        header = ' '.join(t['text'] for t in content if y(t)<300)
        global_subject = USER.search(header)
        global_subject = global_subject.group() if global_subject else None
        title = ' '.join(t['text'] for t in content if 98<y(t)<130 and x(t)<450)
        records = {}
        for tok in content:
            resources = RESOURCE.findall(tok['text'])
            # Only the page heading and actual left-hand table rows assert records.
            if not resources or not (y(tok)<300 or (390<y(tok)<780 and x(tok)<1400)):
                continue
            nearby = header if y(tok)<300 else ' '.join(
                t['text'] for t in content if abs(y(t)-y(tok))<13 and x(t)<1400)
            for resource in resources:
                email = EMAIL.search(nearby)
                user = USER.search(nearby)
                phone = PHONE.search(nearby)
                state = 'PRESENT'
                if resource.startswith('data_flow_'):
                    state = 'DISABLED' if re.search(r'\b(?:disabled|paused|inactive)\b',nearby,re.I) else ('ACTIVE' if re.search(r'continuous|enabled|healthy',nearby,re.I) else 'UNKNOWN')
                if resource.startswith('backup_') and re.search(r'blocked|disabled',nearby,re.I):
                    state = 'BLOCKED'
                fields = {'ocr_text':nearby, 'ocr_box':tok['box'], 'ocr_score':tok['score']}
                if y(tok)<300 and title and not USER.search(title): fields['display_name']=title
                rec = EvidenceRecord(**base, resource_id=resource, system_id=system_for_resource(resource,origin),
                    observed_state=state, user_id=user.group() if user else global_subject,
                    email=email.group() if email else None, phone=phone.group() if phone else None,
                    raw_fields=fields, details='OCR row with pixel coordinates')
                records[resource] = rec
        # Object tables expose filenames; the engine resolves these through explicit catalog links.
        for tok in content:
            if x(tok)<1400 and 390<y(tok)<780:
                match = re.fullmatch(r'[A-Za-z0-9_.-]+\.(?:pdf|jpg|png|zip)',tok['text'])
                if match:
                    name = match.group()
                    records[name] = EvidenceRecord(**base, resource_id=name, observed_state='PRESENT',
                        system_id=origin, raw_fields={'object_name':name, 'ocr_box':tok['box']},
                        details='Object filename read from screenshot')
        return list(records.values()) or [EvidenceRecord(**base, raw_fields={'ocr_text':header},
                                               details='Context screenshot without a visible resource identifier')]
