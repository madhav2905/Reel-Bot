from html.parser import HTMLParser
from types import SimpleNamespace as NS
from summarizer.analysis_schema import AnalysisResult
from bot.formatter import format_result

def res(uploader="Jack’s Dining Room", **kw):
    base = dict(title="Reviewing Hector's Deli", summary="A food review.", detailed_summary="Longer text here.",
                key_takeaways=["one", "two"], tools_mentioned=[], category="Food Review", keywords=["a", "b"],
                action_items=["go"])
    base.update(kw)
    return NS(analysis=AnalysisResult(**base), uploader=uploader,
              url="https://www.instagram.com/reel/ABC/", shortcode="ABC", cached=False)

class Check(HTMLParser):
    def __init__(self): super().__init__(); self.stack = []; self.ok = True
    def handle_starttag(self, t, a): self.stack.append(t)
    def handle_endtag(self, t):
        if not self.stack or self.stack.pop() != t: self.ok = False
def balanced(m):
    c = Check(); c.feed(m); return c.ok and not c.stack

print("##### 1. normal")
ms = format_result(res()); print(len(ms), "message(s)"); print(ms[0]); print(len(ms[0]), "chars")

print("##### 2. special characters")
ms = format_result(res(title="A < B & C > D", summary="Use <script> & 5 > 3"))
parts = ms[0].split("\n\n"); print(parts[0], "|", parts[1])

print("##### 3. huge result")
big = " ".join(f"word{i}" for i in range(1800))
r = res(detailed_summary=big, key_takeaways=[f"takeaway {i} " + "x" * 200 for i in range(5)], tools_mentioned=["T1", "T2"])
ms = format_result(r)
print(len(ms), "messages | sizes:", [len(m) for m in ms], "| all <= 4096:", all(len(m) <= 4096 for m in ms))
print("tags balanced in each:", all(balanced(m) for m in ms), "| last has action items + link:", "Action items" in ms[-1] and "Open the original reel" in ms[-1])
print("no words lost:", all(f"word{i}" in "".join(ms) for i in range(1800)))

print("##### 4. nothing optional")
ms = format_result(res(uploader=""))
print("no 'by' line:", "\nby " not in ms[0], "| no Tools section:", "Tools mentioned" not in ms[0])

print("##### 5. one 9000-char token with & signs")
ms = format_result(res(detailed_summary="a&" * 4500))
print(len(ms), "messages | all <= 4096:", all(len(m) <= 4096 for m in ms), "| tags balanced:", all(balanced(m) for m in ms))