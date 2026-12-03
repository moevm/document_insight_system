import shlex
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


def run_process(cmd):
    return subprocess.run(shlex.split(cmd) if isinstance(cmd, str) else cmd)


def convert_to(filepath, target_format='pdf'):
    if target_format not in ('pdf', 'docx', 'pptx'):
        raise ValueError(f'Неподдерживаемый формат конвертации: {target_format}')
    source = Path(filepath).resolve()
    destination = source.with_suffix('.' + target_format)
    if source == destination:
        return str(source)
    # Separate profiles prevent concurrent workers from forwarding commands to
    # another LibreOffice process. A fresh output directory excludes stale PDFs.
    with TemporaryDirectory(prefix='dis-convert-', dir=source.parent) as directory:
        workspace = Path(directory)
        output = workspace / 'output'
        output.mkdir()
        command = [
            'timeout',
            '3m',
            'soffice',
            '-env:UserInstallation=' + (workspace / 'profile').as_uri(),
            '--headless',
            '--convert-to',
            target_format,
            '--outdir',
            str(output),
            str(source),
        ]
        converted = output / (source.stem + '.' + target_format)
        if run_process(command).returncode != 0 or not converted.is_file():
            raise RuntimeError('LibreOffice не смог преобразовать документ. Проверьте формат и доступность шрифтов.')
        converted.replace(destination)
    return str(destination)
