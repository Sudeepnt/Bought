from pipeline.editorial.store import read_article


def test_article_paragraphs_without_closing_tags_do_not_become_page_boilerplate():
    html = b'''<html><body><p>Unrelated author profile text that should not be selected as a news report.</p>
    <article><p>The company said it has launched a product for developers in a limited public preview.
    <p>The new feature works with existing tools, while availability varies by region and account type.
    <p>The publisher says the rollout begins today and has not provided independent performance benchmarks.</article>
    <p>Unrelated footer information that should not become part of the article.</p></body></html>'''
    article = read_article(html, 'https://example.com/news')
    assert 'launched a product for developers' in article['text']
    assert 'availability varies by region' in article['text']
    assert 'has not provided independent performance' in article['text']
    assert 'author profile' not in article['text']
    assert 'footer information' not in article['text']


def test_article_still_extracts_well_formed_paragraphs():
    html = b'<article><p>The first paragraph contains enough text to qualify as the article body.</p><p>The second paragraph adds reporting and context for the reader.</p></article>'
    assert len(read_article(html, 'https://example.com')['text'].split('\n\n')) == 2
