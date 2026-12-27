import React, { useState, useEffect, useLayoutEffect, useRef, useCallback } from 'react';
import { siteConfig } from '../../utils/contexts/';
import { PageStore, MediaPageStore } from '../../utils/stores/';
import { PageActions } from '../../utils/actions/';
import { escapeHtml, formatInnerLink, inEmbeddedApp, publishedOnDate } from '../../utils/helpers/';
import CommentsList from '../comments/Comments';
import { replaceString } from '../../utils/helpers/';
import { translateString } from '../../utils/helpers/';

function metafield(arr) {
    let i;
    let sep;
    let ret = [];

    if (arr && arr.length) {
        i = 0;
        sep = 1 < arr.length ? ', ' : '';
        while (i < arr.length) {
            ret[i] = (
                <div key={i}>
                    <a href={arr[i].url} title={arr[i].title}>
                        {arr[i].title}
                    </a>
                    {i < arr.length - 1 ? sep : ''}
                </div>
            );
            i += 1;
        }
    }

    return ret;
}

function MediaAuthorBanner(props) {
    return (
        <div className="media-author-banner">
            <div>
                <a className="author-banner-thumb" href={props.link || null} title={props.name}>
                    <span style={{ backgroundImage: 'url(' + props.thumb + ')' }}>
                        <img src={props.thumb} loading="lazy" alt={props.name} title={props.name} />
                    </span>
                </a>
            </div>
            <div>
                <span>
                    <a href={props.link} className="author-banner-name" title={props.name}>
                        <span>{props.name}</span>
                    </a>
                </span>
                {PageStore.get('config-media-item').displayPublishDate && props.published ? (
                    <span className="author-banner-date">
                        {translateString('Published on')} {replaceString(publishedOnDate(new Date(props.published)))}
                    </span>
                ) : null}
            </div>
        </div>
    );
}

function MediaMetaField(props) {
    return (
        <div className={props.id.trim() ? 'media-content-' + props.id.trim() : null}>
            <div className="media-content-field">
                <div className="media-content-field-label">
                    <h4>{props.title}</h4>
                </div>
                <div className="media-content-field-content">{props.value}</div>
            </div>
        </div>
    );
}

export default function ViewerInfoContent(props) {
    const description = props.description.trim();
    const tagsContent =
        !PageStore.get('config-enabled').taxonomies.tags || PageStore.get('config-enabled').taxonomies.tags.enabled
            ? metafield(MediaPageStore.get('media-tags'))
            : [];
    let mediaCategories = MediaPageStore.get('media-categories');

    // Filter to show only LMS courses when in embed mode
    if (inEmbeddedApp()) {
        mediaCategories = mediaCategories.filter(cat => cat.is_lms_course === true);
    }

    const categoriesContent = PageStore.get('config-options').pages.media.categoriesWithTitle
        ? []
        : !PageStore.get('config-enabled').taxonomies.categories ||
            PageStore.get('config-enabled').taxonomies.categories.enabled
          ? metafield(mediaCategories)
          : [];

    let summary = MediaPageStore.get('media-summary');

    summary = summary ? summary.trim() : '';

    const [hasSummary, setHasSummary] = useState('' !== summary);
    const [isContentVisible, setIsContentVisible] = useState('' == summary);
    const [isDescriptionExpanded, setIsDescriptionExpanded] = useState(false);
    const [descriptionOverflows, setDescriptionOverflows] = useState(false);
    const descriptionRef = useRef(null);
    const descriptionInnerRef = useRef(null);

    const measureDescriptionOverflow = useCallback(() => {
        const outer = descriptionRef.current;
        const inner = descriptionInnerRef.current;
        if (!outer || !inner) {
            setDescriptionOverflows(false);
            return;
        }
        const wasCollapsed = outer.classList.contains('is-collapsed');
        if (!wasCollapsed) {
            outer.classList.add('is-collapsed');
        }
        const overflows = inner.offsetHeight > outer.offsetHeight;
        if (!wasCollapsed) {
            outer.classList.remove('is-collapsed');
        }
        setDescriptionOverflows(overflows);
        if (!overflows) {
            setIsDescriptionExpanded(false);
        }
    }, []);

    function onMediaDelete(mediaId) {
        // FIXME: Without delay creates conflict [ Uncaught Error: Dispatch.dispatch(...): Cannot dispatch in the middle of a dispatch. ].
        setTimeout(function () {
            PageActions.addNotification('Media removed. Redirecting...', 'mediaDelete');
            setTimeout(function () {
                window.location.href =
                    siteConfig.url +
                    '/' +
                    MediaPageStore.get('media-data').author_profile.replace(/^\//g, '');
            }, 2000);
        }, 100);

        if (void 0 !== mediaId) {
            console.info("Removed media '" + mediaId + '"');
        }
    }

    function onMediaDeleteFail(mediaId) {
        // FIXME: Without delay creates conflict [ Uncaught Error: Dispatch.dispatch(...): Cannot dispatch in the middle of a dispatch. ].
        setTimeout(function () {
            PageActions.addNotification('Media removal failed', 'mediaDeleteFail');
        }, 100);

        if (void 0 !== mediaId) {
            console.info('Media "' + mediaId + '"' + ' removal failed');
        }
    }

    function onClickLoadMore() {
        setIsContentVisible(!isContentVisible);
    }

    function onClickToggleDescription() {
        setIsDescriptionExpanded(!isDescriptionExpanded);
    }

    useEffect(() => {
        MediaPageStore.on('media_delete', onMediaDelete);
        MediaPageStore.on('media_delete_fail', onMediaDeleteFail);
        return () => {
            MediaPageStore.removeListener('media_delete', onMediaDelete);
            MediaPageStore.removeListener('media_delete_fail', onMediaDeleteFail);
        };
    }, []);

    useLayoutEffect(() => {
        if (hasSummary || !description) {
            setDescriptionOverflows(false);
            return;
        }
        measureDescriptionOverflow();
    }, [description, hasSummary, isDescriptionExpanded, measureDescriptionOverflow]);

    useEffect(() => {
        if (hasSummary || !description) {
            return undefined;
        }
        PageStore.on('window_resize', measureDescriptionOverflow);
        return () => {
            PageStore.removeListener('window_resize', measureDescriptionOverflow);
        };
    }, [description, hasSummary, measureDescriptionOverflow]);

    const authorLink = formatInnerLink(props.author.url, siteConfig.url);
    const authorThumb = formatInnerLink(props.author.thumb, siteConfig.url);

    function setTimestampAnchors(text) {
        function wrapTimestampWithAnchor(match, string) {
            let split = match.split(':'),
                s = 0,
                m = 1;

            while (split.length > 0) {
                s += m * parseInt(split.pop(), 10);
                m *= 60;
            }

            const wrapped = `<a href="#" data-timestamp="${s}" class="video-timestamp">${match}</a>`;
            return wrapped;
        }

        const timeRegex = new RegExp('((\\d)?\\d:)?(\\d)?\\d:\\d\\d', 'g');
        return text.replace(timeRegex, wrapTimestampWithAnchor);
    }

    return (
        <div className="media-info-content">
            {void 0 === PageStore.get('config-media-item').displayAuthor ||
            null === PageStore.get('config-media-item').displayAuthor ||
            !!PageStore.get('config-media-item').displayAuthor ? (
                <MediaAuthorBanner
                    link={authorLink}
                    thumb={authorThumb}
                    name={props.author.name}
                    published={props.published}
                />
            ) : null}

            <div className="media-content-banner">
                <div className="media-content-banner-inner">
                    {hasSummary ? <div className="media-content-summary">{summary}</div> : null}
                    {(!hasSummary || isContentVisible) && description ? (
                        <div
                            ref={descriptionRef}
                            className={
                                'media-content-description' +
                                (!hasSummary && !isDescriptionExpanded ? ' is-collapsed' : '')
                            }
                        >
                            <div
                                ref={descriptionInnerRef}
                                className="media-content-description-inner"
                                dangerouslySetInnerHTML={{ __html: setTimestampAnchors(escapeHtml(description)) }}
                            ></div>
                        </div>
                    ) : null}
                    {hasSummary ? (
                        <button className="load-more" onClick={onClickLoadMore}>
                            {isContentVisible ? translateString('SHOW LESS') : translateString('SHOW MORE')}
                        </button>
                    ) : descriptionOverflows ? (
                        <button className="load-more" onClick={onClickToggleDescription}>
                            {isDescriptionExpanded ? translateString('SHOW LESS') : translateString('SHOW MORE')}
                        </button>
                    ) : null}
                    {tagsContent.length ? (
                        <MediaMetaField
                            value={tagsContent}
                            title={1 < tagsContent.length ? translateString('Tags') : translateString('Tag')}
                            id="tags"
                        />
                    ) : null}
                    {categoriesContent.length ? (
                        <MediaMetaField
                            value={categoriesContent}
                            title={
                                inEmbeddedApp()
                                    ? (1 < categoriesContent.length
                                        ? translateString('Courses')
                                        : translateString('Course'))
                                    : (1 < categoriesContent.length
                                        ? translateString('Categories')
                                        : translateString('Category'))
                            }
                            id="categories"
                        />
                    ) : null}
                </div>
            </div>

            <CommentsList />
        </div>
    );
}
