"""
Say why Google Merchant Center is refusing us, in one run.

A failed push shows the admin panel one line from Google, and for anything
to do with access that line names an account number and nothing else --
neither who was refused nor what to grant them. This asks the questions
behind it in order and prints the answer to each:

    python manage.py merchant_doctor

Read-only. It fetches a token and does GETs; it publishes, changes and
deletes nothing, so it is safe to run against production -- which is the only
place the credentials exist, so it is also the only place it says anything.
"""

from django.core.management.base import BaseCommand

from products import merchant


class Command(BaseCommand):
    help = 'Diagnose the Google Merchant Center connection without changing anything.'

    def handle(self, *args, **options):
        results = merchant.diagnose()

        for check in results:
            mark = 'OK  ' if check['ok'] else 'FAIL'
            style = self.style.SUCCESS if check['ok'] else self.style.ERROR
            self.stdout.write(style(f"{mark} {check['title']}"))
            for line in (check['detail'] or '').splitlines():
                if line.strip():
                    self.stdout.write(f'       {line.strip()}')

        self.stdout.write('')
        if all(check['ok'] for check in results):
            self.stdout.write(self.style.SUCCESS(
                'Nothing wrong with the connection. If a product still will not '
                'list, the problem is that product: open it in the admin panel '
                'and read the readiness panel, or run merchant_sync --product <id>.'
            ))
        else:
            self.stdout.write(self.style.WARNING(
                'Fix the first FAIL above and run this again; each check depends '
                'on the ones before it.'
            ))
