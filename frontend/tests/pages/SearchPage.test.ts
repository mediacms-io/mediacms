import '../_support/setupMediaCMS';
import { installMediaCMSGlobal } from '../_support/mediacmsGlobal';
import { searchResultsLayout } from '../../src/static/js/pages/SearchPage';

describe('pages/SearchPage searchResultsLayout', () => {
    afterEach(() => {
        installMediaCMSGlobal();
    });

    test('defaults to the list layout for tag and category results', () => {
        expect(searchResultsLayout('news', '')).toEqual({
            className: 'search-results-wrap items-list-hor',
            horizontalItemsOrientation: true,
        });
        expect(searchResultsLayout('', 'music')).toEqual({
            className: 'search-results-wrap items-list-hor',
            horizontalItemsOrientation: true,
        });
    });

    test('keeps the list layout for plain text search when the grid setting is on', () => {
        installMediaCMSGlobal({ features: { listings: { tagCategorySearchGrid: true } } });
        expect(searchResultsLayout('', '')).toEqual({
            className: 'search-results-wrap items-list-hor',
            horizontalItemsOrientation: true,
        });
    });

    test('uses the grid layout for tag and category results when the setting is on', () => {
        installMediaCMSGlobal({ features: { listings: { tagCategorySearchGrid: true } } });
        expect(searchResultsLayout('news', '')).toEqual({
            className: 'search-results-wrap items-list-ver',
            horizontalItemsOrientation: false,
        });
        expect(searchResultsLayout('', 'music')).toEqual({
            className: 'search-results-wrap items-list-ver',
            horizontalItemsOrientation: false,
        });
    });
});
