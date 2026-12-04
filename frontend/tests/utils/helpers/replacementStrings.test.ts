import { replaceString, formatTimeAgo } from '../../../src/static/js/utils/helpers/replacementStrings';

declare global {
    interface Window {
        REPLACEMENTS?: Record<string, string>;
    }
}

describe('js/utils/helpers', () => {
    describe('replacementStrings', () => {
        describe('replaceString', () => {
            const originalReplacements = window.REPLACEMENTS;

            beforeEach(() => {
                delete window.REPLACEMENTS;
            });

            afterEach(() => {
                window.REPLACEMENTS = originalReplacements;
            });

            test('Returns the original word when window.REPLACEMENTS is undefined', () => {
                delete window.REPLACEMENTS;
                const input = 'Hello World';
                const output = replaceString(input);
                expect(output).toBe(input);
            });

            test('Replaces a single occurrence based on window.REPLACEMENTS map', () => {
                window.REPLACEMENTS = { Hello: 'Hi' };
                const output = replaceString('Hello World');
                expect(output).toBe('Hi World');
            });

            test('Replaces multiple occurrences of the same key', () => {
                window.REPLACEMENTS = { foo: 'bar' };
                const output = replaceString('foo foo baz foo');
                expect(output).toBe('bar bar baz bar');
            });

            test('Applies all entries in window.REPLACEMENTS (sequential split/join)', () => {
                window.REPLACEMENTS = { a: 'A', A: 'X' };
                // First replaces 'a'->'A' and then 'A'->'X'
                const output = replaceString('aAaa');
                expect(output).toBe('XXXX');
            });

            test('Supports empty string replacements (deletion)', () => {
                window.REPLACEMENTS = { remove: '' };
                const output = replaceString('please remove this');
                expect(output).toBe('please  this');
            });

            test('Handles overlapping keys by iteration order', () => {
                window.REPLACEMENTS = { ab: 'X', b: 'Y' };
                // First replaces 'ab' -> 'X', leaving no 'b' from that sequence, then replace standalone 'b' -> 'Y'
                const output = replaceString('zab+b');
                expect(output).toBe('zX+Y');
            });

            test('Works with special regex characters since split/join is literal', () => {
                window.REPLACEMENTS = { '.': 'DOT', '*': 'STAR', '[]': 'BRACKETS' };
                const output = replaceString('a.*b[]c.');
                expect(output).toBe('aDOTSTARbBRACKETScDOT');
            });
        });

        describe('formatTimeAgo', () => {
            const originalReplacements = window.REPLACEMENTS;

            beforeEach(() => {
                delete window.REPLACEMENTS;
                jest.useFakeTimers();
                jest.setSystemTime(new Date('2026-12-03T12:00:00Z'));
            });

            afterEach(() => {
                jest.useRealTimers();
                window.REPLACEMENTS = originalReplacements;
            });

            const ago = (ms: number) => formatTimeAgo(new Date(Date.now() - ms));
            const day = 24 * 60 * 60 * 1000;

            test('Fills a {n} placeholder for singular and plural units', () => {
                window.REPLACEMENTS = {
                    'week ago': 'vor {n} Woche',
                    'weeks ago': 'vor {n} Wochen',
                    'month ago': 'vor {n} Monat',
                    'months ago': 'vor {n} Monaten',
                    'year ago': 'vor {n} Jahr',
                    'years ago': 'vor {n} Jahren',
                    'day ago': 'vor {n} Tag',
                    'days ago': 'vor {n} Tagen',
                    'hour ago': 'vor {n} Stunde',
                    'minute ago': 'vor {n} Minute',
                    'second ago': 'vor {n} Sekunde',
                    'seconds ago': 'vor {n} Sekunden',
                };
                expect(ago(8 * day)).toBe('vor 1 Woche');
                expect(ago(65 * day)).toBe('vor 2 Monaten');
                expect(ago(400 * day)).toBe('vor 1 Jahr');
                expect(ago(Math.round(5.2 * 365 * day))).toBe('vor 5 Jahren');
                expect(ago(1.2 * day)).toBe('vor 1 Tag');
                expect(ago(3.2 * day)).toBe('vor 3 Tagen');
            });

            test.each([
                [
                    'fr',
                    {
                        'week ago': 'il y a {n} semaine',
                        'weeks ago': 'il y a {n} semaines',
                        'years ago': 'il y a {n} ans',
                    },
                    'il y a 1 semaine',
                    'il y a 2 semaines',
                    'il y a 5 ans',
                ],
                [
                    'es',
                    { 'week ago': 'hace {n} semana', 'weeks ago': 'hace {n} semanas', 'years ago': 'hace {n} años' },
                    'hace 1 semana',
                    'hace 2 semanas',
                    'hace 5 años',
                ],
                [
                    'he',
                    { 'week ago': 'לפני {n} שבוע', 'weeks ago': 'לפני {n} שבועות', 'years ago': 'לפני {n} שנים' },
                    'לפני 1 שבוע',
                    'לפני 2 שבועות',
                    'לפני 5 שנים',
                ],
                [
                    'ur',
                    { 'week ago': '{n} ہفتہ پہلے', 'weeks ago': 'ہفتے پہلے', 'years ago': 'سال پہلے' },
                    '1 ہفتہ پہلے',
                    '2 ہفتے پہلے',
                    '5 سال پہلے',
                ],
            ])('Fills {n} for %s without a stray leading number', (_lang, strings, oneWeek, twoWeeks, fiveYears) => {
                window.REPLACEMENTS = strings as Record<string, string>;
                expect(ago(8 * day)).toBe(oneWeek);
                expect(ago(15 * day)).toBe(twoWeeks);
                expect(ago(Math.round(5.2 * 365 * day))).toBe(fiveYears);
            });

            test('Leaves just now to replaceString', () => {
                window.REPLACEMENTS = { 'just now': 'gerade eben' };
                expect(ago(1000)).toBe('gerade eben');
            });

            test('Falls back to replaceString when the value has no {n}', () => {
                window.REPLACEMENTS = { 'days ago': 'vor einigen Tagen' };
                expect(ago(3.2 * day)).toBe('3 vor einigen Tagen');
            });

            test('Returns the English timeago text when REPLACEMENTS is undefined', () => {
                delete window.REPLACEMENTS;
                expect(ago(3.2 * day)).toBe('3 days ago');
            });

            test('Falls back to replaceString when the unit has no entry', () => {
                window.REPLACEMENTS = { 'week ago': 'vor {n} Woche' };
                expect(ago(3.2 * day)).toBe('3 days ago');
            });
        });
    });
});
