from pathlib import Path

from basic_selenium_test import BasicSeleniumTest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.wait import WebDriverWait


class FileLoadTestSelenium(BasicSeleniumTest):
    def upload_file(self, path, report=True):
        self.open_upload()
        is_report = bool(self.driver.find_elements(By.ID, 'work-type'))
        if is_report != report:
            self.skipTest('The account is configured for a different document type')
        self.driver.find_element(By.ID, 'upload_file').send_keys(path)
        wait = WebDriverWait(self.driver, 20)
        wait.until(EC.element_to_be_clickable((By.ID, 'upload_upload_button'))).click()
        wait.until(EC.url_contains(self.get_url('/results/')))
        title = wait.until(EC.presence_of_element_located((By.ID, 'results_title')))
        self.assertEqual(title.text, Path(path).name)
        self.driver.implicitly_wait(0)
        try:
            WebDriverWait(self.driver, 240).until(
                EC.presence_of_element_located(
                    (By.CSS_SELECTOR, '#results_table, #check-processing[data-processing="false"]')
                )
            )
            self.assertTrue(self.driver.find_elements(By.ID, 'results_table'), 'Document processing failed')
        finally:
            self.driver.implicitly_wait(30)

    def test_report_load_docx(self):
        self.upload_file(self.param[3])

    def test_report_load_doc(self):
        self.upload_file(self.param[4])

    def test_report_load_pres(self):
        self.upload_file(self.param[5], report=False)
