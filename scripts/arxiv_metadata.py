"""Extract abstracts directly from official listing and abstract HTML pages."""
import re
from lxml import html
from redate_archive import key, text


def labelled(node):
    value = text(node)
    return value.partition(':')[2].strip() if ':' in value else value


def listing_metadata(content, allowed):
    root = html.fromstring(content)
    records = {}
    for node in root.xpath('//*[@id="dlpage"]//dt'):
        links = node.xpath('.//a[@title="Abstract"]/@href')
        if not links:
            continue
        identifier = key({'id': links[0]})
        if identifier not in allowed or identifier in records:
            continue
        details = node.getnext()
        if details is None or details.tag != 'dd':
            continue
        titles = details.xpath('.//*[contains(concat(" ",normalize-space(@class)," ")," list-title ")]')
        abstracts = details.xpath('.//p[contains(concat(" ",normalize-space(@class)," ")," mathjax ")]')
        if not titles or not abstracts or not text(abstracts[0]):
            continue
        subjects = details.xpath('.//*[contains(concat(" ",normalize-space(@class)," ")," list-subjects ")]')
        records[identifier] = dict(
            id=identifier, title=labelled(titles[0]), summary=text(abstracts[0]),
            authors=[text(a) for a in details.xpath('.//*[contains(@class,"list-authors")]//a')],
            categories=re.findall(r'\(([\w.-]+)\)', text(subjects[0])) if subjects else [],
            abs=f'https://arxiv.org/abs/{identifier}', pdf=f'https://arxiv.org/pdf/{identifier}',
            comment=None)
    return records


def abstract_metadata(content, identifier):
    root = html.fromstring(content)
    titles = root.xpath('//meta[@name="citation_title"]/@content')
    abstracts = root.xpath('//blockquote[contains(concat(" ",normalize-space(@class)," ")," abstract ")]')
    if not titles or not abstracts or not labelled(abstracts[0]):
        raise ValueError(f'Incomplete official abstract page: {identifier}')
    primary = root.xpath('//meta[@name="citation_arxiv_id"]/@content')
    if primary and key({'id': primary[0]}) != identifier:
        raise ValueError(f'Abstract identity mismatch: {identifier}')
    subjects = root.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," subjects ")]')
    return dict(id=identifier, title=titles[0], summary=labelled(abstracts[0]),
                authors=root.xpath('//meta[@name="citation_author"]/@content'),
                categories=re.findall(r'\(([\w.-]+)\)', text(subjects[0])) if subjects else [],
                abs=f'https://arxiv.org/abs/{identifier}', pdf=f'https://arxiv.org/pdf/{identifier}', comment=None)
