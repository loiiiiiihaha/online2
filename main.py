import asyncio
import json
from datetime import datetime
from pathlib import Path

import flet as ft
import requests


BASE_URL = "https://www.jma.go.jp/bosai"
AREA_URL = f"{BASE_URL}/common/const/area.json"
ASSETS = Path(__file__).with_name("assets")
WEATHER_CODES_PATH = Path(__file__).with_name("weather_codes.json")

BACKGROUND = "#EEF4F4"
COLOR_SCHEME = "#006B62"
FONT_COLOR = "#173332"
HEADER_BG = "#FFFFFF"

# JMA reuses a single daytime icon for several related forecast codes.
ICON_GROUPS = {
    "100": "100 123 124 130 131",
    "101": "101 132",
    "102": "102 103 106 107 108 120 121 140",
    "104": "104 105 160 170",
    "110": "110 111",
    "112": "112 113 114 118 119 122 125 126 127 128",
    "115": "115 116 117 181",
    "200": "200 209 231",
    "201": "201 223",
    "202": "202 203 206 207 208 220 221 240",
    "204": "204 205 250 260 270",
    "210": "210 211",
    "212": "212 213 214 218 219 222 224 225 226",
    "215": "215 216 217 228 229 230 281",
    "300": "300 304 306 328 329 350",
    "301": "301",
    "302": "302",
    "303": "303 309 322",
    "308": "308",
    "311": "311 316 320 323 324 325",
    "313": "313 317 321",
    "314": "314 315 326 327",
    "400": "340 400 405 425 426 427 450",
    "401": "401",
    "402": "402",
    "403": "403 409",
    "406": "406 407",
    "411": "361 411 420",
    "413": "371 413 421",
    "414": "414 422 423",
}
DAY_ICONS = {
    code: f"{icon}.svg"
    for icon, codes in ICON_GROUPS.items()
    for code in codes.split()
}
BASIC_WEATHER = {"1": "晴", "2": "曇", "3": "雨", "4": "雪"}


def fetch_json(url):
    response = requests.get(url, timeout=12)
    response.raise_for_status()
    return response.json()


def value_at(values, index):
    if index >= len(values) or values[index] in (None, ""):
        return None
    return values[index]


def build_forecast(reports):
    days = {}

    # The API can return multiple forecast regions and temperature stations.
    # Use the first entry of each relevant series and keep its name with its data.
    for report in reports:
        for series in report["timeSeries"]:
            if not series["areas"]:
                continue
            area = series["areas"][0]
            name = area["area"]["name"]
            for index, timestamp in enumerate(series["timeDefines"]):
                when = datetime.fromisoformat(timestamp)
                date = when.date().isoformat()

                code = value_at(area.get("weatherCodes", []), index)
                if code is not None:
                    day = days.setdefault(date, {})
                    description = value_at(area.get("weathers", []), index)
                    # Short-range reports include more detailed wording.
                    if "code" not in day or description:
                        day.update(code=str(code), weather=description, region=name)

                for api_key, field in (("tempsMin", "min"), ("tempsMax", "max")):
                    value = value_at(area.get(api_key, []), index)
                    if value is not None:
                        days.setdefault(date, {}).setdefault(field, (value, name))

                # JMA short-range temperatures are associated with time slots.
                # 09:00 means the daytime maximum, 00:00 the morning minimum.
                temperature = value_at(area.get("temps", []), index)
                if temperature is not None and when.hour in (0, 9):
                    field = "min" if when.hour == 0 else "max"
                    days.setdefault(date, {})[field] = (temperature, name)

    return [(date, day) for date, day in sorted(days.items()) if "code" in day]


def image_source(filename):
    for directory in ("", "weather"):
        relative_path = Path(directory) / filename
        if (ASSETS / relative_path).is_file():
            return relative_path.as_posix()
    return f"{BASE_URL}/forecast/img/{filename}"


def temperature_text(temperature):
    if temperature is None:
        return "—"
    value, station = temperature
    return f"{value} °C · {station}"


def forecast_card(date, day, weather_codes):
    code = day["code"]
    info = weather_codes.get(code)
    filename = info[0] if info else DAY_ICONS.get(code)
    weather = day["weather"] or (
        info[3] if info else BASIC_WEATHER.get(code[:1], "天気不明")
    )
    items = [ft.Text(date, color=COLOR_SCHEME, weight=ft.FontWeight.BOLD)]
    if filename:
        items.append(ft.Image(src=image_source(filename), width=64, height=48))
    items.extend(
        [
            ft.Text(" ".join(weather.split()), size=17, weight=ft.FontWeight.BOLD),
            ft.Text(day["region"], color=FONT_COLOR),
            ft.Text(f"最高 {temperature_text(day.get('max'))}", color="#9D3A20"),
            ft.Text(f"最低 {temperature_text(day.get('min'))}", color="#235B96"),
        ]
    )
    return ft.Container(
        col={"xs": 12, "sm": 6, "lg": 4, "xl": 3},
        bgcolor=HEADER_BG,
        padding=18,
        border_radius=14,
        content=ft.Column(items, spacing=7),
    )


async def main(page: ft.Page):
    page.title = "週間天気予報"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.theme = ft.Theme(color_scheme_seed=COLOR_SCHEME)
    page.bgcolor = BACKGROUND
    page.padding = 0
    page.scroll = ft.ScrollMode.AUTO
    page.window.width = 1200
    page.window.height = 760

    header = ft.Container(
        bgcolor=HEADER_BG,
        padding=18,
        content=ft.Row(
            [
                ft.Icon(ft.Icons.WB_SUNNY, color=COLOR_SCHEME),
                ft.Text("週間天気予報", size=23, weight=ft.FontWeight.BOLD),
            ]
        ),
    )
    heading = ft.Text("地域を選択", size=24, weight=ft.FontWeight.BOLD)
    status = ft.Text("地域一覧を読み込み中…", color=FONT_COLOR)
    cards = ft.ResponsiveRow(spacing=12, run_spacing=12)
    menu = ft.Column(spacing=2)
    weather_codes = {}

    if WEATHER_CODES_PATH.is_file():
        try:
            with WEATHER_CODES_PATH.open(encoding="utf-8-sig") as file:
                weather_codes = json.load(file)
        except (OSError, ValueError) as error:
            print(f"Could not read weather_codes.json: {error}")

    request_number = 0

    async def show_forecast(code, name):
        nonlocal request_number
        request_number += 1
        current_request = request_number
        heading.value = name
        status.value = "天気予報を読み込み中…"
        cards.controls = []
        page.update()

        try:
            reports = await asyncio.to_thread(
                fetch_json, f"{BASE_URL}/forecast/data/forecast/{code}.json"
            )
            days = build_forecast(reports)
            result = [forecast_card(date, day, weather_codes) for date, day in days]
            message = "" if result else "表示できる天気予報がありません。"
        except (requests.RequestException, ValueError, TypeError, KeyError) as error:
            print(f"Forecast error for {code}: {error}")
            result = []
            message = "天気予報を取得できませんでした。地域をもう一度選択してください。"

        if current_request == request_number:
            cards.controls = result
            status.value = message
            page.update()

    async def select_area(event):
        code, name = event.control.data
        await show_forecast(code, name)

    async def load_areas(event=None):
        menu.controls = [ft.Text("地域一覧を読み込み中…")]
        page.update()
        try:
            areas = await asyncio.to_thread(fetch_json, AREA_URL)
            offices = areas["offices"]
            groups = []
            for center in areas["centers"].values():
                tiles = [
                    ft.ListTile(
                        title=ft.Text(offices[code]["name"]),
                        subtitle=ft.Text(code),
                        data=(code, offices[code]["name"]),
                        on_click=select_area,
                    )
                    for code in center["children"]
                    if code in offices
                ]
                if tiles:
                    groups.append(ft.ExpansionTile(title=ft.Text(center["name"]), controls=tiles))
        except (requests.RequestException, ValueError, TypeError, KeyError) as error:
            print(f"Area list error: {error}")
            status.value = "地域一覧を取得できませんでした。"
            menu.controls = [ft.TextButton("再読み込み", on_click=load_areas)]
            page.update()
            return

        menu.controls = groups
        if "130000" in offices:
            await show_forecast("130000", offices["130000"]["name"])
        else:
            status.value = "一覧から地域を選択してください。"
            page.update()

    page.add(
        header,
        ft.Container(
            padding=16,
            content=ft.ResponsiveRow(
                [
                    ft.Container(
                        col={"xs": 12, "md": 4, "lg": 3},
                        bgcolor=HEADER_BG,
                        border_radius=14,
                        padding=12,
                        content=ft.Column(
                            [
                                ft.Text("地域一覧", weight=ft.FontWeight.BOLD),
                                ft.Container(
                                    height=430,
                                    content=ft.Column([menu], scroll=ft.ScrollMode.AUTO),
                                ),
                            ]
                        ),
                    ),
                    ft.Container(
                        col={"xs": 12, "md": 8, "lg": 9},
                        content=ft.Column([heading, status, cards], spacing=12),
                    ),
                ],
                spacing=16,
                run_spacing=16,
            ),
        ),
    )
    await load_areas()


if __name__ == "__main__":
    ft.run(main, assets_dir=str(ASSETS))
