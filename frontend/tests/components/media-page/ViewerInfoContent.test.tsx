import '../../_support/setupMediaCMS';
import React from 'react';
import { renderIntoContainer } from '../../_support/render';
import { MediaPageStore, PageStore } from '../../../src/static/js/utils/stores/';
import ViewerInfoContent from '../../../src/static/js/components/media-page/ViewerInfoContent';

jest.mock('../../../src/static/js/utils/stores/', () => require('../../_support/compD_storeMocks').mockStoresModule());
jest.mock('../../../src/static/js/utils/actions/', () => require('../../_support/compD_storeMocks').mockActionsModule());
jest.mock('../../../src/static/js/components/comments/Comments', () => () => null);

const mediaStore = MediaPageStore as any;
const pageStore = PageStore as any;

describe('components/media-page/ViewerInfoContent', () => {
    beforeEach(() => {
        mediaStore.__reset({ 'media-tags': [], 'media-categories': [], 'media-summary': '' });
        pageStore.__reset({
            'config-enabled': { taxonomies: {} },
            'config-options': { pages: { media: { categoriesWithTitle: false } } },
            'config-media-item': { displayAuthor: false },
        });
    });

    function description(text: string) {
        const { container, unmount } = renderIntoContainer(<ViewerInfoContent author={{ name: 'A', url: '/user/a', thumb: '/a.jpg' }} description={text} published="2024-01-01" />);
        return { element: container.querySelector('.media-content-description') as HTMLElement, unmount };
    }

    test('Timestamps in the description become links', () => {
        const { element, unmount } = description('Intro at 1:02:03 & outro at 4:05');
        expect(element.textContent).toBe('Intro at 1:02:03 & outro at 4:05');
        expect(Array.from(element.querySelectorAll('a.video-timestamp')).map((a) => [a.textContent, a.getAttribute('data-timestamp')])).toEqual([
            ['1:02:03', '3723'],
            ['4:05', '245'],
        ]);
        unmount();
    });

    test('A tag left open in the description is shown as text, not closed by the timestamp link', () => {
        const { element, unmount } = description('<img src=x onerror=alert(1) 0:05');
        expect(element.querySelector('img')).toBeNull();
        expect(element.textContent).toBe('<img src=x onerror=alert(1) 0:05');
        expect(element.querySelectorAll('a.video-timestamp')).toHaveLength(1);
        unmount();
    });
});
