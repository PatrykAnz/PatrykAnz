import json
import os
import time
from datetime import date
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ASCII_ART = [
    "                     +S##?.                       ",
    "            ;*?+,   ;@+,?@%  :*??;                ",
    "          ,S@S*S#,  .;..?@S *@#**#%               ",
    "          %@% .%S, .:*%#@%,.@@; :S?               ",
    "    .;+:. S@S, .  +#@@#?;,,:S@S;::       :++:     ",
    "   *#SS@S,:#@#%*:,@#%@+,%##S%%S@#SS?:  :S@#S#S:   ",
    "  :@%  S@? .+%#SS?+#?%S%#S*%S%?*S#?S@+ S@%. ;@%   ",
    "   *?,.#@* .;*?#*S?*#%?S#*##%%##%@#+@S.S@% .%S;   ",
    "      .#@%:%#####*%S%##%S##%#S%%%SS%#?:#@S        ",
    " ;%SS%;+S@#S%%%#@#SS#SS%;%SSSS#SS?*##%#@#; ;?%%?: ",
    "?@S?%@@%*????%#S%S@%:       ,*#S%#S*?%%?;;S@@SS@@*",
    "#@;  ,?#SSS##S??#@*           :##?%#S%%%S@#?,  *@@",
    ";%S+  ,*%%????S##*::,.      ,::;S#S??%%S#?,  :S##*",
    "    :S#%%SSSS%?SS:;?%%?.  +%%?+:*#SS%%SS#S*   :;, ",
    "   .##%S%%%%%S#@*.??#*;, ,;+SS*:,@##%?%%?#@?      ",
    "   .S#@S..+S@#S@* ...    ,. ... :@S#@S+?#S@S      ",
    " :?+.%##,+##??S%%        ,.     +SS?%@S.S@#; *%*. ",
    ".#@*;S@S:##?S##*?,    ,:.,:     ?+#@?S@,%@#, ,*@? ",
    " +##@#?.*@###?###*     :+;,    ,#@####S ;#@#??#@+ ",
    "   ,,.,?@@#%;%@%##:   ;*+*+,  .S###?S##+.:*S#S%;  ",
    "     +#@S*,:S@%?###;   :+;.  ,S@#?##??S##S*,      ",
    "    :@@?  ,#@%*#S#%+?:     .*%%##S*S@S%S#@@#,     ",
    "    ,#@?:,:@#%#S*@S ,?%*++%#?.?#?##*S#, .+#@*     ",
    "     ;S##; +#@@#+%#.  :?SS?:  ?#+%@%S@:,SS@#,     ",
    "       .    .+S@#%??:        ,*?%#@#@?  ;*+.      ",
    "           +?: *@@###,     .+?S@@S%*:             ",
    "          ;@#,.*@@*?#S+.  .?%##+,                 ",
    "          .S@##@#?  .:?S: :###, +;                ",
    "            :+*;,    ;,S% .S@#*;#S                ",
    "                     ?SS:  .?#@#%,                ",
]

COLOR_SCHEME = {
    "background": "#0F1014",
    "title": "#be95ff",
    "key": "#E77FD6",
    "value": "#C0C0CC",
    "separator": "#777885",
    "logo_code": "#be95ff",
    "stats_title": "#7fc9d6",
    "github_stats_value": "#a4a4b1",
    "hobbies": "#67B3E6",
    "section_divider": "#585b70",
}

STATS_QUERY = """
query($login: String!) {
  user(login: $login) {
    repositories(first: 1, privacy: PUBLIC, ownerAffiliations: OWNER, isFork: false) { totalCount }
    contributionsCollection { contributionCalendar { totalContributions } }
  }
}
"""


def calculate_age(birth_date, today):
    return today.year - birth_date.year - ((today.month, today.day) < (birth_date.month, birth_date.day))


def fetch_json(url, headers=None, body=None):
    request = Request(url, data=body, headers={"User-Agent": "profile-readme", **(headers or {})})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=20) as response:
                return json.load(response)
        except (OSError, ValueError) as error:
            retryable = not isinstance(error, HTTPError) or error.code == 429 or error.code >= 500
            if attempt == 2 or not retryable:
                raise
            time.sleep(2 ** attempt)


def get_github_stats(username, token):
    if not token:
        raise ValueError("GITHUB_TOKEN is empty")
    body = json.dumps({"query": STATS_QUERY, "variables": {"login": username}}).encode()
    reply = fetch_json("https://api.github.com/graphql", {"Authorization": f"Bearer {token}"}, body)
    user = (reply.get("data") or {}).get("user")
    if reply.get("errors") or not user:
        raise ValueError("GitHub returned no profile data")
    return {
        "repos": user["repositories"]["totalCount"],
        "contributions": user["contributionsCollection"]["contributionCalendar"]["totalContributions"],
    }


def get_monkeytype_stats(username):
    """Return the plain English 60 s result, or None: the profile works without it."""
    try:
        data = fetch_json(f"https://api.monkeytype.com/users/{username}/profile?isUid=false")["data"]
        best = max(
            row["wpm"]
            for row in data["personalBests"]["time"]["60"]
            if row["language"] == "english" and not row.get("punctuation") and not row.get("numbers")
        )
        board = data["allTimeLbs"]["time"]["60"]["english"]
        # Round up: rank 5 of 1000 is "Top 1%", never "Top 0%".
        return {"wpm": best, "top_percent": -(-board["rank"] * 100 // board["count"])}
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError) as error:
        print(f"Monkeytype skipped: {type(error).__name__}")
        return None


def generate_neofetch_svg(file_path="neofetch.svg", github_username="PatrykAnz", github_token=None, today=None):
    today = today or date.today()
    github_stats = get_github_stats(github_username, github_token)
    print(f"GitHub stats: {github_stats}")
    monkeytype_stats = get_monkeytype_stats(github_username)
    typing_hobby = "Typing"
    if monkeytype_stats:
        typing_hobby += f" (MT: {monkeytype_stats['wpm']:.0f}WPM, Top {monkeytype_stats['top_percent']}%)"
    USER_DATA = {
        "System": "Linux Arch, Windows, macOS",
        "User": "Patryk Anzorge",
        "Role": "DevOps Engineer",
        "Certs": "AZ-400, AZ-104, Terraform Associate",
        "Uptime": f"{calculate_age(date(2004, 1, 28), today)} years",
        "Platform": "Azure, AWS, GCP",
        "Tooling": "Terraform, Kubernetes, Python",
        "Location": "Poland",
        "Repos": f"{github_stats['repos']} public",
        "Contributions": f"{github_stats['contributions']:,} in the last year",
        "Hobbies": f"{typing_hobby} • Cycling (PB 150km in 1 day) • Gym",
    }
    USER_DATA = {key: escape(value) for key, value in USER_DATA.items()}
    ASCII_ART_COLOR = "#b4befe"
    ASCII_ART_OPACITY = 0.8
    ascii_art_lines = ASCII_ART
    ascii_svg_lines = ""
    start_y = 20
    start_x = 12
    line_height = 14.4
    for i, line in enumerate(ascii_art_lines):
        y_pos = start_y + (i * line_height)
        escaped_line = escape(line, quote=False)
        ascii_svg_lines += f'        <text x="{start_x}" y="{y_pos}" text-anchor="start" xml:space="preserve">{escaped_line}</text>\n'
    svg_content = f"""<svg width="1000" height="450" viewBox="0 0 1000 450" fill="none" xmlns="http://www.w3.org/2000/svg">
    <rect width="1000" height="450" fill="{COLOR_SCHEME['background']}" rx="10" ry="10"/>
    <style>
        .mono {{ font: 14px 'Cascadia Code', 'JetBrains Mono', monospace; }}
        .art-mono {{ font: 12px 'Cascadia Code', 'JetBrains Mono', 'Courier New', monospace; fill: {ASCII_ART_COLOR}; opacity: {ASCII_ART_OPACITY}; white-space: pre; }}
        .title {{ fill: {COLOR_SCHEME['title']}; font-weight: bold; }}
        .key {{ fill: {COLOR_SCHEME['key']}; }}
        .value {{ fill: {COLOR_SCHEME['value']}; }}
        .separator {{ fill: {COLOR_SCHEME['separator']}; }}
        .logo-code {{ fill: {COLOR_SCHEME['logo_code']}; opacity: 0.7; }}
        .stats-title {{ fill: {COLOR_SCHEME['stats_title']}; font-weight: bold; }}
        .github-stats-value {{ fill: {COLOR_SCHEME['github_stats_value']}; font-weight: normal; }}
        .hobbies {{ fill: {COLOR_SCHEME['hobbies']}; }}
    </style>
    <g class="art-mono">
{ascii_svg_lines}    </g>
    <g class="mono" transform="translate(396, 40)">
        <text x="0" y="0" class="title">patrykanz@github</text>
        <text x="0" y="20" class="separator">{'-' * len('patrykanz@github')}</text>
        <text x="0" y="45" class="key">System:</text>
        <text x="125" y="45" class="value">{USER_DATA['System']}</text>
        <text x="0" y="65" class="key">User:</text>
        <text x="125" y="65" class="value">{USER_DATA['User']}</text>
        <text x="0" y="85" class="key">Role:</text>
        <text x="125" y="85" class="value">{USER_DATA['Role']}</text>
        <text x="0" y="105" class="key">Certs:</text>
        <text x="125" y="105" class="value">{USER_DATA['Certs']}</text>
        <text x="0" y="125" class="key">Uptime:</text>
        <text x="125" y="125" class="value">{USER_DATA['Uptime']}</text>
        <text x="0" y="145" class="key">Platform:</text>
        <text x="125" y="145" class="value">{USER_DATA['Platform']}</text>
        <text x="0" y="165" class="key">Tooling:</text>
        <text x="125" y="165" class="value">{USER_DATA['Tooling']}</text>
        <text x="0" y="185" class="key">Location:</text>
        <text x="125" y="185" class="value">{USER_DATA['Location']}</text>
        <text x="0" y="215" class="title">GitHub</text>
        <text x="0" y="225" class="separator">{'-' * len('GitHub')}</text>
        <text x="0" y="245" class="key">Repositories:</text>
        <text x="125" y="245" class="github-stats-value">{USER_DATA['Repos']}</text>
        <text x="0" y="265" class="key">Contributions:</text>
        <text x="125" y="265" class="github-stats-value">{USER_DATA['Contributions']}</text>
        <text x="0" y="295" class="title">Hobbies</text>
        <text x="0" y="305" class="separator">{'-' * len('Hobbies')}</text>
        <text x="0" y="330" class="hobbies">{USER_DATA['Hobbies']}</text>
    </g>
</svg>"""
    destination = Path(file_path)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent, delete=False) as f:
            temporary = Path(f.name)
            f.write(svg_content.strip())
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    print(f"Successfully generated SVG file: {file_path}")

if __name__ == "__main__":
    generate_neofetch_svg(github_token=os.getenv("GITHUB_TOKEN"))
