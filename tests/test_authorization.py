from basic_selenium_test import BasicSeleniumTest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.wait import WebDriverWait


class AuthTestSelenium(BasicSeleniumTest):
    def check_auth(self, login_param, password_param):
        URL = self.get_url('/login/')
        self.get_driver().get(URL)
        self.get_driver().implicitly_wait(30)
        login = self.get_driver().find_element(By.ID, "login_text_field")
        login.clear()
        login.send_keys(login_param)
        password = self.get_driver().find_element(By.ID, "password_text_field")
        password.clear()
        password.send_keys(password_param)
        login_button = self.get_driver().find_element(By.ID, "login_button")
        login_button.click()

    def test_loading(self):
        URL = self.get_url('/login/')
        self.get_driver().get(URL)
        self.get_driver().implicitly_wait(30)
        obj = self.get_driver().find_element(By.CLASS_NAME, "form-group")
        self.assertNotEquals(obj, None)

    def test_failed_auth(self):
        self.check_auth('wrong_login', 'wrong_password')
        WebDriverWait(self.driver, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, '#login_text_field.is-invalid'))
        )
        self.assertEqual(self.driver.current_url, self.get_url('/login/'))

    def test_complete_auth(self):
        self.authorization()
        self.assertEqual(self.driver.find_element(By.ID, 'user_info').text, self.param[1])
