import os

base = "http://127.0.0.1:" + str(int(os.getenv("OLU_PORT", "8000")))
from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=os.getenv("OLU_BROWSER"))
    errors = []
    tab = b.new_page(viewport={"width": 390, "height": 844})
    tab.set_default_timeout(20000)
    tab.on("pageerror", lambda e: errors.append(str(e)))
    tab.on(
        "response",
        lambda r: errors.append((r.status, r.url)) if r.status >= 400 else None,
    )
    for slug, needle in [
        ("parliament", "Простежити"),
        ("case?n=8313", "Поправки"),
        ("roll?id=25565", "Знайдено"),
        ("member?code=mp-sn54_skl9", "Обрання"),
        ("sources", "S35"),
        ("bills?q=8313", "8313"),
        ("votes?q=8313", "8313"),
        ("history?reg=504%2F96-вр", "Календар"),
        ("case?n=14000", "відшкодування"),
        ("doc?reg=4695-20&article=55", "Стаття 55"),
        ("requests", "Створити"),
    ]:
        try:
            tab.goto(base + "/#" + slug)
            tab.wait_for_function(
                's=>document.querySelector("#content").innerText.includes(s)',
                arg=needle,
            )
            print(
                slug, tab.evaluate("document.documentElement.scrollWidth"), flush=True
            )
            assert tab.evaluate("document.documentElement.scrollWidth") <= 390
            if slug.startswith("roll"):
                tab.select_option("select[name=choice]", "for")
                tab.click("#filter button")
                tab.get_by_text("Знайдено · 273", exact=True).wait_for()
            if slug == "sources":
                tab.get_by_text("Стан синхронізації", exact=True).first.wait_for()
                tab.get_by_text("Зміни протоколів", exact=True).first.wait_for()
                assert tab.locator(".syncrow").count() == 9
            if slug == "requests":
                tab.on("dialog", lambda dialog: dialog.accept())
                tab.locator("button[data-create]").first.click()
                tab.click("[data-action=reviewed]")
                tab.wait_for_selector("[data-action=authorised]")
                tab.click("[data-action=remove]")
                tab.wait_for_selector("[data-action=remove]", state="detached")
                print("draft flow OK")
        except Exception as x:
            errors.append((slug, str(x)[:150], tab.inner_text("#content")[:180]))
    tab.goto(base + "/#ask")
    tab.fill("#question", "Хто голосував за проєкт № 8313?")
    tab.locator(
        "#hero form button[type=submit],#hero form button:not([type])"
    ).first.click()
    tab.get_by_text("За · 273 →", exact=True).first.wait_for()
    print("assistant navigation OK")
    print("Errors", errors)
    b.close()
    assert not errors
