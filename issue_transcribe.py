# 게시글에 붙은 음성 파일을 글자로 바꾸고 요약해서 댓글로 단다
# 제한: 파일 하나 최대 3분. 하루 총량은 게시글 수로 막는다(한 사람 하루 100개 = 최대 300분 연습 기간)
import json, os, re, subprocess, sys, urllib.request
from collections import Counter

FILE_LIMIT = 180
MAX_BYTES = 25 * 1024 * 1024
body = os.environ.get("ISSUE_BODY", "")
urls = re.findall(r"https://github\.com/user-attachments/files/\d+/[^\s)\]]+", body)
urls = [u for u in urls if re.search(r"\.(mp3|m4a|wav|webm|ogg|aac|flac)$", u, re.I)]

def comment(text):
    open("comment.md", "w", encoding="utf-8").write(text)

if not urls:
    comment("음성 파일을 찾지 못했어요. 게시글 아래쪽에 음성 파일(mp3, m4a, wav 등)을 붙여서 다시 올려 주세요. 파일 하나는 최대 3분이에요.")
    sys.exit(0)

url = urls[0]
ext = "." + url.rsplit(".", 1)[-1].lower()
path = "input" + ext
try:
    req = urllib.request.Request(url, headers={"User-Agent": "voice-file-summary"})
    with urllib.request.urlopen(req, timeout=60) as r, open(path, "wb") as f:
        total = 0
        while True:
            chunk = r.read(1024 * 256)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_BYTES:
                comment("파일이 너무 커요. 25메가바이트 이하, 길이 3분 이하로 올려 주세요.")
                sys.exit(0)
            f.write(chunk)
except Exception:
    comment("파일을 내려받지 못했어요. 다시 올려 주세요.")
    sys.exit(0)

# 길이 먼저 확인
try:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path],
        text=True, timeout=60)
    duration = float(json.loads(out)["format"]["duration"])
except Exception:
    comment("이 파일을 읽지 못했어요. 음성 파일이 맞는지, 깨지지 않았는지 확인해 주세요.")
    sys.exit(0)
if duration > FILE_LIMIT:
    comment(f"파일 하나는 최대 3분까지예요. 이 파일은 {int(duration // 60)}분 {int(duration % 60)}초예요. 3분 이하로 잘라서 올려 주세요.")
    sys.exit(0)

try:
    from faster_whisper import WhisperModel
    model = WhisperModel("base", device="cpu", compute_type="int8", cpu_threads=4)
    segments, info = model.transcribe(path, language="ko", beam_size=5, vad_filter=True)
    text = "".join(seg.text for seg in segments).strip()
except Exception:
    comment("변환에 실패했어요. 다른 파일로 다시 올려 주세요.")
    sys.exit(0)
if not text:
    comment("말소리를 찾지 못했어요. 다른 파일을 올려 주세요.")
    sys.exit(0)

# 핵심 문장 뽑기 요약
def sentences(t):
    parts = [s.strip() for s in re.split(r"(?<=[.!?。])\s+|\n+", t.replace("\n", " ")) if len(s.strip()) >= 4]
    if len(parts) <= 2 and len(t) > 90:
        parts = [s.strip() for s in re.split(r"(?<=,|그리고|그래서|하지만|그런데|다음으로|마지막으로)\s+", t) if len(s.strip()) >= 4]
    return parts

STOP = set("그리고 하지만 그래서 그런데 저는 제가 우리 이거 그거 저거 이게 그게 합니다 입니다 있어요 없어요 해요 돼요 같은 대한 통해 위해 오늘 내일 지금 조금 정말 너무 아주 그냥 일단 먼저 다음 이번 지난 것 수 때 등 및 또는 혹은 만약 경우 정도 부분 내용 이야기 말씀 생각 확인 진행 관련 사용 방법".split())
JOSA = re.compile(r"(에서는|에게서|으로|에서|에게|한테|까지|부터|처럼|보다|은|는|이|가|을|를|에|의|와|과|도|만|로)$")
def words(s):
    out = []
    for w in re.findall(r"[가-힣a-zA-Z0-9]{2,}", s):
        if len(w) >= 4:
            w = JOSA.sub("", w)
        if len(w) >= 2 and w not in STOP:
            out.append(w)
    return out

sents = sentences(text)
freq = Counter(words(text))
scored = []
for i, s in enumerate(sents):
    ws = words(s)
    score = sum(freq[w] for w in ws) / max(1, len(ws) ** 0.5)
    if i == 0:
        score *= 1.25
    if re.search(r"\d", s):
        score *= 1.15
    scored.append((score, i, s))
top = sorted(scored, reverse=True)[:5]
best = top[0][2] if top else text
keys = [s for _, _, s in sorted(top, key=lambda x: x[1])]
dec = [s for s in sents if re.search(r"(결정|하기로|확정|합의|채택|승인|정했|선정)", s)
       and not re.search(r"(안 하기로|하지 않기로|취소|보류)", s)][:5]
todo = [s for s in sents if re.search(r"(해야|할 일|담당|준비해|준비하|보내|제출|확인해|확인하|연락|작성|검토|마무리|까지|기한|마감|부탁|요청)", s)
        and not re.search(r"(안 하기로|하지 않기로|취소|보류)", s)][:6]
kw = [w for w, _ in freq.most_common(10)]

def block(title, items, empty):
    lines = [f"### {title}"]
    lines += [f"- {s}" for s in items] if items else [empty]
    return "\n".join(lines)

comment("\n\n".join([
    "## 음성 파일 요약",
    f"**한 줄 요약:** {best}",
    block("주요 내용", keys, "내용이 없어요."),
    block("결정 사항", dec, "결정으로 보이는 문장을 찾지 못했어요."),
    block("할 일", todo, "할 일로 보이는 문장을 찾지 못했어요."),
    "### 핵심 단어\n" + (", ".join(kw) if kw else "없어요."),
    "### 전체 기록\n" + text,
    "---\n요약은 핵심 문장을 뽑는 방식이라 세부 내용이 빠질 수 있어요. 결정 사항과 날짜는 전체 기록과 맞춰 보세요.",
]))
print("done", round(duration))
