"""Capture real dashboard screenshots from the running database-backed app."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
URL=os.getenv('SCREENSHOT_URL','http://127.0.0.1:8502')
OUT=Path('docs/screenshots');OUT.mkdir(parents=True,exist_ok=True)
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,executable_path=os.getenv('CHROMIUM_BINARY'),args=['--no-sandbox','--disable-dev-shm-usage','--disable-gpu'])
    page=browser.new_page(viewport={'width':1520,'height':1800},device_scale_factor=1)
    page.goto(URL,wait_until='domcontentloaded',timeout=60000)
    page.locator('[data-testid=stSidebar] label').filter(has_text='Climate Impact').wait_for(timeout=90000)
    page.locator('[data-testid=stSidebar] label').filter(has_text='Climate Impact').click(force=True)
    page.get_by_text('Live Climate Impact Intelligence',exact=True).wait_for(timeout=45000)
    page.get_by_text('Climate Impact Executive Summary',exact=True).first.wait_for(timeout=45000)
    page.wait_for_timeout(2300)
    page.screenshot(path=str(OUT/'climate_overview.png'),full_page=True)
    for tab,heading,filename in [
        ('Live Monitoring','Live environmental conditions','climate_live.png'),
        ('Climate Trends','Monthly mean temperature','climate_trends.png'),
        ('Carbon Emissions','Carbon emission intelligence','climate_emissions.png'),
        ('Future Predictions','Future trend scenarios','climate_predictions.png')]:
        page.get_by_text(tab,exact=True).first.click(force=True)
        page.get_by_text(heading,exact=True).first.wait_for(timeout=30000)
        page.wait_for_timeout(1600)
        page.screenshot(path=str(OUT/filename),full_page=True)
    browser.close()
