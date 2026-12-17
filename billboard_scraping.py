"""Billboard Hot 100 を取得し、アーティストごとのランクイン回数を集計する。"""
import argparse
import collections
import re

import pandas as pd
import requests
from bs4 import BeautifulSoup

URL = "https://www.billboard.com/charts/hot-100/"
CSV_FILENAME = "CSV_billboard.csv"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; billboard-scraper)"}

# 共演表記の区切り。単語境界(前後の空白)を必須にして、
# "XXXTentacion" や "Lil Nas X" などの名前の一部を誤って分割しないようにする。
SEPARATOR_RE = re.compile(r"\s+(?:Featuring|featuring|Feat\.|With|with|&|x|X|\+)\s+|,\s*")

# Excel などで開いたときに数式として解釈される先頭文字(CSV インジェクション対策)
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

# カンマを含むが分割してはいけないアーティスト名
NAMES_WITH_COMMA = [
    "Tyler, The Creator",
    "Earth, Wind & Fire",
    "Crosby, Stills, Nash & Young",
    "Blood, Sweat & Tears",
]


def fetch_html(url=URL):
    """指定URLのHTMLを取得する。"""
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.text


def parse_chart(html):
    """HTMLから (rank, song, artist) の DataFrame を作る。"""
    soup = BeautifulSoup(html, "html.parser")
    rows = []

    # 現行のページ構造(2021年後半以降)
    for row in soup.select("div.o-chart-results-list-row-container"):
        title_tag = row.select_one("h3#title-of-a-story")
        artist_tag = title_tag.find_next_sibling("span") if title_tag else None
        if title_tag and artist_tag:
            rows.append((title_tag.get_text(strip=True), artist_tag.get_text(strip=True)))

    # 旧ページ構造(CSV_billboard.csv を作成した当時)
    if not rows:
        songs = soup.find_all("span", {"class": "chart-element__information__song"})
        artists = soup.find_all("span", {"class": "chart-element__information__artist"})
        rows = [(s.get_text(strip=True), a.get_text(strip=True)) for s, a in zip(songs, artists)]

    if not rows:
        raise RuntimeError("チャートが見つかりません。Billboard のページ構造が変わった可能性があります。")

    return pd.DataFrame(
        [(rank, song, artist) for rank, (song, artist) in enumerate(rows, start=1)],
        columns=["rank", "song", "artist"],
    )


def escape_csv_value(value):
    """数式として実行されないよう、危険な先頭文字の前に ' を付ける。"""
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


def unescape_csv_value(value):
    """escape_csv_value で付けた ' を取り除く。"""
    if isinstance(value, str) and value.startswith("'") and value[1:].startswith(FORMULA_PREFIXES):
        return value[1:]
    return value


def save_csv(df, filename=CSV_FILENAME):
    """CSV インジェクション対策をした上で CSV に保存する。"""
    safe = df.copy()
    for col in ("song", "artist"):
        safe[col] = safe[col].map(escape_csv_value)
    safe.to_csv(filename, index=False, encoding="utf-8-sig")  # Excel で文字化けしないよう BOM 付き


def load_csv(filename=CSV_FILENAME):
    """save_csv で保存した CSV を読み込み、エスケープを元に戻す。"""
    df = pd.read_csv(filename, encoding="utf-8-sig")
    for col in ("song", "artist"):
        df[col] = df[col].map(unescape_csv_value)
    return df


def split_artists(credit):
    """'A Featuring B & C' のような表記を ['A', 'B', 'C'] に分割する。"""
    # 連続する空白を1つにまとめる。空白が大量に続く入力で
    # SEPARATOR_RE の処理時間が2乗で伸びる(ReDoS)のを防ぐ。
    credit = " ".join(credit.split())

    # カンマ入りの名前は一時的にプレースホルダーへ置き換えてから分割する
    protected = {}
    for k, name in enumerate(NAMES_WITH_COMMA):
        if name in credit:
            key = f"\0{k}\0"
            protected[key] = name
            credit = credit.replace(name, key)

    names = []
    for part in SEPARATOR_RE.split(credit):
        part = part.strip()
        for key, name in protected.items():
            part = part.replace(key, name)
        if part:
            names.append(part)
    return names


def count_artists(df):
    """トップ100の中で各アーティストが何回ランクインしたかを数える。"""
    counter = collections.Counter()
    for credit in df["artist"]:
        # 同じ曲に同じ名前が2回出ても1曲として数える
        counter.update(set(split_artists(credit)))
    return counter


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--from-csv",
        action="store_true",
        help=f"Webから取得せず、保存済みの {CSV_FILENAME} を集計する",
    )
    parser.add_argument("--top", type=int, default=20, help="表示する上位件数(既定: 20)")
    args = parser.parse_args()

    if args.from_csv:
        df = load_csv()
    else:
        df = parse_chart(fetch_html())
        save_csv(df)

    for artist, n in count_artists(df).most_common(args.top):
        print(f"{n:3d}  {artist}")


if __name__ == "__main__":
    main()
