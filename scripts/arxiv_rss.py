"""Parse the official RSS announcement date and new-submission abstracts."""
import re
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree as ET

ARXIV = '{http://arxiv.org/schemas/atom}'
DC = '{http://purl.org/dc/elements/1.1/}'


def parse_rss(content, category):
    root = ET.fromstring(content)
    channel = root.find('channel')
    if channel is None:
        raise ValueError('Not a complete RSS channel')
    # pubDate explicitly denotes the announcement date. Keep the printed date;
    # lastBuildDate and conversion to Beijing time must not change the issue.
    day = parsedate_to_datetime(channel.findtext('pubDate', '')).date().isoformat()
    records = {}
    for item in channel.findall('item'):
        description = item.findtext('description', '')
        kind = (item.findtext(ARXIV + 'announce_type') or '').strip()
        if not kind:
            match = re.search(r'Announce Type:\s*([\w-]+)', description)
            kind = match[1] if match else ''
        if not kind:
            raise ValueError('Missing announcement type')
        if kind != 'new':
            continue
        published = item.findtext('pubDate')
        if published and parsedate_to_datetime(published).date().isoformat() != day:
            raise ValueError('Item and feed announcement dates disagree')
        link = item.findtext('link', '').strip()
        match = re.fullmatch(r'https?://arxiv\.org/abs/([\w./-]+)', link)
        if not match:
            raise ValueError('Invalid arXiv abstract link')
        identifier = re.sub(r'v\d+$', '', match[1])
        title = (item.findtext('title') or '').strip()
        abstract = description.partition('Abstract:')[2].strip()
        categories = [value.text.strip() for value in item.findall('category') if value.text]
        if not title or not abstract or category not in categories:
            raise ValueError(f'Incomplete new RSS item: {identifier}')
        if identifier in records:
            raise ValueError(f'Duplicate new RSS item: {identifier}')
        creator = (item.findtext(DC + 'creator') or '').strip()
        records[identifier] = dict(
            id=identifier, title=title, summary=abstract,
            authors=[name.strip() for name in creator.split(',') if name.strip()],
            authors_text=creator, categories=categories, comment=None,
            abs=f'https://arxiv.org/abs/{identifier}', pdf=f'https://arxiv.org/pdf/{identifier}',
            announcement_date=day, archive_date_basis='announcement',
            announcement_source=f'https://rss.arxiv.org/rss/{category}')
    return day, records
