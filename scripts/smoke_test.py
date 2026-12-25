"""Run against a populated real PostgreSQL database."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from streamlit.testing.v1 import AppTest
at=AppTest.from_file(str(ROOT/'app.py'),default_timeout=90).run()
assert not at.exception and not at.error
for page in ['Live Weather','Forecast Analytics','Weather Trends','Anomaly Detection','Climate Impact','Reports','Data Pipeline Health','Settings']:
    at.radio[0].set_value(page).run()
    assert not at.exception and not at.error, f'{page}: {at.exception}, {at.error}'
    if page=='Climate Impact':
        for section in ['Live Monitoring','Climate Trends','Carbon Emissions','Future Predictions','Overview']:
            at.get('segmented_control')[0].set_value(section).run()
            assert not at.exception and not at.error, f'Climate {section}: {at.exception}, {at.error}'
            print('PASS: Climate '+section)
    print(f'PASS: {page}')
for question in [
    'Which city is currently the hottest?',
    'Which city has experienced the greatest temperature anomaly?',
    'How are carbon emissions changing?',
    'What are the predicted temperature trends for Pune?',
]:
    at.text_input[0].set_value(question)
    next(button for button in at.button if button.label == 'Send').click()
    at.run()
    assert not at.exception and not at.error
print('PASS: all nine dashboard pages, five climate sections and the floating assistant')
