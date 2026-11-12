"""Serialize authorized method content as bounded UTF-8 Markdown."""
from dataclasses import dataclass
import re


class DocumentError(Exception):
    def __init__(self, message: str, status: int = 413):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class DocumentOptions:
    maxInputBytes: int = 2_000_000
    maxOutputBytes: int = 20_000_000

    def __post_init__(self):
        if any(type(value) is not int or value <= 0
               for value in (self.maxInputBytes, self.maxOutputBytes)):
            raise ValueError('Document byte limits must be positive integers.')


def plainMarkdown(value: object) -> str:
    return re.sub(r'([\\`*_{}\[\]<>#+.!|$])', r'\\\1', str(value or '').replace('\n', ' '))


def methodMarkdown(method) -> str:
    sections = [f'# {plainMarkdown(method.name)}',
                f'ID: {method.ID}  \nDate: {plainMarkdown(method.date)}  \nAuthor: {plainMarkdown(method.author)}']
    for index, step in enumerate(method.operations, 1):
        sections.extend([f'## {index}. {plainMarkdown(step.name)}', step.description])
    if method.references:
        sections.append('## References')
        for ref in method.references:
            label = plainMarkdown(': '.join(value for value in (ref.namespace, ref.ID) if value))
            link = ref.link
            if re.match(r'^https?://[^\s<>]+$', link or ''):
                sections.append(f'- [{label}](<{link}>)')
            else:
                sections.append(f'- {label}')
    return '\n\n'.join(sections) + '\n'


def markdownDocument(method, options: DocumentOptions) -> bytes:
    def textValues():
        yield from (method.name, method.date, method.author)
        for step in method.operations:
            yield step.name
            yield step.description
        for reference in method.references:
            yield from (reference.namespace, reference.ID, reference.link)

    size = 0
    for value in textValues():
        text = str(value or '')
        # Check character count before allocating an encoded copy of a huge field.
        if len(text) > options.maxInputBytes - size:
            raise DocumentError('Method text exceeds input size limit.')
        size += len(text.encode('utf-8'))
        if size > options.maxInputBytes:
            raise DocumentError('Method text exceeds input size limit.')
    content = methodMarkdown(method)
    if len(content) > options.maxOutputBytes:
        raise DocumentError('Generated Markdown exceeds output size limit.')
    encoded = content.encode('utf-8')
    if len(encoded) > options.maxOutputBytes:
        raise DocumentError('Generated Markdown exceeds output size limit.')
    return encoded
