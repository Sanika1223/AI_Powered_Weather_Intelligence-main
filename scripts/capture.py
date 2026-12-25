"""Optional screenshots from the real running application; no fake data."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
URL=os.environ.get('SCREENSHOT_URL','http://127.0.0.1:8502')
OUT=Path('docs/screenshots'); OUT.mkdir(parents=True,exist_ok=True)
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,executable_path=os.environ.get('CHROMIUM_BINARY'),args=['--no-sandbox','--disable-dev-shm-usage','--disable-gpu'])
    page=browser.new_page(viewport={'width':1520,'height':1870},device_scale_factor=1)
    page.goto(URL,wait_until='domcontentloaded',timeout=60000)
    page.get_by_text('Current conditions',exact=False).first.wait_for(timeout=90000)
    page.wait_for_timeout(3500)
    page.screenshot(path=str(OUT/'overview.png'),full_page=True)
    # Select actual radiobutton text; wait for each page's unique heading.
    for label,heading,filename in [
        ('Forecast Analytics','Forecast accuracy','forecast_accuracy.png'),
        ('Weather Trends','Historical weather trends','weather_trends.png'),
        ('Data Pipeline Health','Data quality & pipeline health','pipeline_health.png'),
        ('AI Weather Assistant','AI weather & climate assistant','assistant.png')]:
        page.locator('[data-testid=stSidebar] label').filter(has_text=label).click(force=True)
        page.get_by_text(heading,exact=True).first.wait_for(timeout=30000)
        if label=='AI Weather Assistant':
            page.get_by_role('textbox',name='Ask about the weather').fill('Which city is currently the hottest?')
            page.get_by_role('button',name='Ask assistant').click()
            page.get_by_text('has the highest temperature',exact=False).first.wait_for(timeout=30000)
        page.wait_for_timeout(1600)
        page.screenshot(path=str(OUT/filename),full_page=True)
    page.locator('[data-testid=stSidebar] label').filter(has_text='Overview').click(force=True)
    page.get_by_text('Current conditions',exact=False).first.wait_for(timeout=30000)
    page.set_viewport_size({'width':430,'height':932})
    page.wait_for_timeout(2000)
    page.screenshot(path=str(OUT/'overview_mobile.png'),full_page=True)
    browser.close()
