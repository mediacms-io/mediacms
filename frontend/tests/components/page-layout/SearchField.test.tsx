import '../../_support/setupMediaCMS';
import React from 'react';
import { renderIntoContainer, act } from '../../_support/render';
import { SearchFieldStore } from '../../../src/static/js/utils/stores/';
import { LayoutContext } from '../../../src/static/js/utils/contexts/LayoutContext';
import { UserProvider } from '../../../src/static/js/utils/contexts/UserContext';
import { SearchField } from '../../../src/static/js/components/page-layout/PageHeader/SearchField';

jest.mock('../../../src/static/js/utils/stores/', () => require('../../_support/compD_storeMocks').mockStoresModule());
jest.mock('../../../src/static/js/utils/actions/', () => require('../../_support/compD_storeMocks').mockActionsModule());

const searchStore = SearchFieldStore as any;

describe('components/page-layout/SearchField', () => {
    beforeEach(() => {
        searchStore.__reset({ 'search-query': '' });
    });

    function predictions(query: string, titles: string[]) {
        const { container, unmount } = renderIntoContainer(
            <LayoutContext.Provider value={{ visibleMobileSearch: false } as any}>
                <UserProvider>
                    <SearchField />
                </UserProvider>
            </LayoutContext.Provider>
        );
        act(() => {
            searchStore.emit('load_predictions', query, titles);
        });
        const items = Array.from(container.querySelectorAll('.search-predictions-item span')) as HTMLElement[];
        return { items, unmount };
    }

    test('Matches of the query are shown in bold', () => {
        const { items, unmount } = predictions('cat', ['Cat videos & more', 'concatenate cats']);
        expect(items.map((item) => item.innerHTML)).toEqual(['<b>Cat</b> videos &amp; more', 'con<b>cat</b>enate <b>cat</b>s']);
        unmount();
    });

    test('Titles without a match are listed as they are', () => {
        const { items, unmount } = predictions('dog', ['Cat videos']);
        expect(items.map((item) => item.innerHTML)).toEqual(['Cat videos']);
        unmount();
    });

    test('A tag left open in a title is shown as text, not closed by the bold markup', () => {
        const { items, unmount } = predictions('foo', ['<img src=x onerror=alert(1) foo']);
        expect(items[0].querySelector('img')).toBeNull();
        expect(items[0].textContent).toBe('<img src=x onerror=alert(1) foo');
        expect(items[0].querySelector('b')?.textContent).toBe('foo');
        unmount();
    });

    test('Overlapping matches are bolded once each, left to right', () => {
        const { items, unmount } = predictions('aa', ['aaa']);
        expect(items[0].innerHTML).toBe('<b>aa</b>a');
        unmount();
    });
});
