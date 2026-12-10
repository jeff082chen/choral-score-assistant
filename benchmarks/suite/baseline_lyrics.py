#!/usr/bin/env python3
"""Put the rule-based lyric reading (pipeline/lyrics.py: text band + tesseract) into a suite's results as one more
"model", so that summary.py scores it with the same definitions as the vision models.

usage: baseline_lyrics.py JOB_DIR SUITE_DIR/lyr_NAME [--label "tesseract eng (rules)"]
JOB_DIR/work/lyrics.json must exist (run pipeline/lyrics.py on the job first, with the language to be measured).
"""
import argparse, json, os


def main():
    ap = argparse.ArgumentParser(description=__doc__); ap.add_argument('job_dir'); ap.add_argument('items')
    ap.add_argument('--label', default='tesseract (rules)')
    a = ap.parse_args()
    ly = json.load(open(os.path.join(a.job_dir, 'work', 'lyrics.json')))
    items = json.load(open(os.path.join(a.items, 'items.json')))['items']
    res = os.path.join(os.path.dirname(os.path.abspath(a.items)), 'results'); os.makedirs(res, exist_ok=True)
    out = os.path.join(res, os.path.basename(os.path.normpath(a.items)) + '.jsonl')
    with open(out, 'a') as f:
        for it in items:
            sid = it['id'].split('.', 1)[1]
            syl = [t['text'] for t in sorted(ly.get(sid, {}).get('syllables', []), key=lambda t: t['x'])]
            f.write(json.dumps(dict(id=it['id'], part=it['part'], clef='', task='lyrics', think='n/a', model=a.label,
                                    reference_syllables=it['syllables'], answer=dict(syllables=syl), seconds=0,
                                    output_tokens=0), ensure_ascii=False) + '\n')
    print(out, len(items))


if __name__ == '__main__':
    main()
