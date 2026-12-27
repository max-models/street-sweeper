// @ts-check
// The shared max-models docs setup (@max-models/maxpages): served at
// https://max-models.github.io/street-sweeper/, with math, the API reference and a link check.
import { defineDocs } from '@max-models/maxpages';

export default defineDocs({
	repo: 'street-sweeper',
	title: 'street-sweeper',
	description: 'Plans runs that cover the streets you have not run yet.',
	pythonPackage: 'street_sweeper',
	nav: [
		{ label: 'Getting started', link: '/getting-started/installation/' },
		{ label: 'Web app', link: '/web-app/' },
		{ label: 'Examples', link: '/examples/' },
		{ label: 'Algorithms', link: '/algorithms/' },
		{ label: 'Development', link: '/development/docs/' },
		{ label: 'API', link: '/api/street_sweeper/' },
	],
	sidebar: [
		{
			label: 'Getting started',
			items: [
				{ label: 'Installation', slug: 'getting-started/installation' },
				{ label: 'Quickstart', slug: 'getting-started/quickstart' },
			],
		},
		{
			label: 'Guides',
			items: [
				{ label: 'Web app', slug: 'web-app' },
				{ label: 'Your area', slug: 'your-area' },
				{ label: 'Your runs', slug: 'your-runs' },
			],
		},
		{
			label: 'Examples',
			items: [
				{ autogenerate: { directory: 'examples' } },
				{ label: 'Scripts', items: [{ autogenerate: { directory: 'example-scripts' } }] },
			],
		},
		{
			label: 'Background',
			items: [
				{ label: 'Algorithms and settings', slug: 'algorithms' },
				{ label: 'Map matching', slug: 'map-matching' },
				{ label: 'Design', slug: 'design' },
			],
		},
		{
			label: 'Development',
			items: [
				{ label: 'Building the docs', slug: 'development/docs' },
				{ label: 'Publishing', slug: 'development/publishing' },
			],
		},
	],
});
