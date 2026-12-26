"""公開頁（歡迎、介紹、隱私、條款、找不到頁面）的基本檢查。"""
import unittest

import welcome_pages as pages


class PublicPagesTest(unittest.TestCase):
    def test_login_page_links_to_privacy_and_terms(self):
        html = pages.render_welcome_page()
        self.assertIn('href="/privacy"', html)
        self.assertIn('href="/terms"', html)

    def test_undecided_facts_are_marked_not_invented(self):
        html = pages.render_privacy_page() + pages.render_terms_page()
        if pages.CONTACT is None:
            self.assertIn("聯絡方式：尚未公布", html)
        if pages.FEE_NOTE is None:
            self.assertIn("收費方式尚未公布", html)

    def test_footer_does_not_link_to_itself(self):
        for path, render in (("/about", pages.render_about_page), ("/privacy", pages.render_privacy_page),
                             ("/terms", pages.render_terms_page)):
            footer = render().split("<footer", 1)[1]
            self.assertNotIn(f'href="{path}"', footer)

    def test_not_found_page_has_a_way_back(self):
        self.assertIn('href="/"', pages.render_not_found_page())


if __name__ == "__main__":
    unittest.main()
