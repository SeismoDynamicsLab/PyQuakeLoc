"""Recognize measured progress and heartbeat updates from the workflow CLI."""
import re

BAR = re.compile(r'\[(?P<bar>[#=\-]+)\]\s+(?:(?P<completed>\d+(?:\.\d+)?)/(?P<total>\d+(?:\.\d+)?)\s+\(\d+%\)|(?P<working>working))\s+\|\s+\d+s')


def progress_match(line):
    return BAR.search(line)


def output_lines(pending, text):
    """Expose an unfinished carriage-return status immediately, without a newline."""
    parts = re.split(r'[\r\n]', pending + text)
    pending = parts.pop()
    if progress_match(pending):
        parts.append(pending)
    return parts, pending


class LogFilter:
    """Send progress to the status widget and retain ordinary log lines once."""
    def __init__(self):
        self.pending = ''

    def feed(self, text, final=False):
        parts = re.split(r'[\r\n]', self.pending + text)
        self.pending = parts.pop()
        if final:
            parts.append(self.pending)
            self.pending = ''
        result = []
        for line in parts:
            line = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', line)
            if not line or progress_match(line):
                continue
            # Stage completion summaries remain logs, without a second bar.
            line = re.sub(r'\s+\[#+\](?=\s*\|)', '', line)
            result.append(line + '\n')
        return ''.join(result)


def status_text(line):
    """Use the native graphical bar without duplicating its ASCII counterpart."""
    text = re.sub(r'\s*\[[#=\-]+\]', '', line).strip()
    trial = re.fullmatch(r'Bootstrap trials (\d+/\d+) \((\d+%)\) \| (\d+)s(?: \| (.*))?', text)
    if trial:
        count, percent, elapsed, detail = trial.groups()
        text = f'Bootstrap: {count} trials processed ({percent}) | {elapsed} s elapsed'
        if detail == 'failed':
            text += ' | Last trial failed'
        elif detail and detail != 'complete':
            text += ' | ' + detail.removeprefix('complete | ').capitalize()
    return text


STAGE_NAMES = {
    'Download waveforms': 'download', 'Phase picking': 'pick',
    'Event association': 'associate', 'Absolute location': 'absolute',
    'Magnitude calculation': 'magnitude', 'Location quality': 'absolute_uncertainty',
    'Relative relocation': 'relocate', 'Relative location': 'relocate',
    'CT differential times': 'ct', 'CC differential times': 'cc',
    'Bootstrap uncertainty': 'bootstrap', 'Bootstrap': 'bootstrap',
}


def stage_record(line):
    """Versioned stages each print [1/1]; identify the stage by its actual label."""
    match = re.match(r'^\[(\d+)/(\d+)\]\s+(.*?)\s*\|\s*(.*)$', line)
    if not match:
        return None
    label = re.sub(r'\s*\[[#=\-]+\]', '', match[3]).strip()
    stage = STAGE_NAMES.get(label)
    return (stage, match[4].strip(), int(match[1]))
