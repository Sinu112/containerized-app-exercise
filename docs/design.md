# Interface design and implementation

[Project overview](../README.md) · [Development](development.md) · [Project 4 checklist](project4-checklist.md)

ReportLens uses a calm, spacious interface to make a short sequence clear:
add a report, check its details, and understand the checked results. The visual
work covers page composition, responsive behavior, controls, information
hierarchy and feedback, as well as color.

## Desktop composition

![Desktop intake page](images/desktop.png)

The workspace sidebar was replaced by a compact top navigation with three
destinations: **Read a report**, **Report history**, and **Reading guide**. This
leaves a wider, continuous canvas for the task. The selected destination uses a
dark capsule, while the other links remain quiet and readable.

A large introductory visual pairs a short headline with decorative glass-like
objects. A broad white curve connects this visual to the operating surface
below. The intake form and a short explanation share that surface, reducing
the number of nested bordered cards. The three workflow steps sit at the seam
between the introduction and the work.

The page uses a bounded content width, generous section spacing, restrained
dividers, and a clear type hierarchy. Photo actions have capsule outlines; the
continue control uses a separate circular arrow to emphasize progression.

## Mobile composition

<img src="images/mobile.png" width="390" alt="Mobile intake layout with photo controls visible in the first screen">

The mobile page reorganizes the composition instead of simply shrinking desktop
columns. Navigation moves to its own row; the introductory visual becomes
compact; the curved white surface spans the screen; and supporting information
stacks after the primary capture task. At the documented 390-pixel viewport, the
photo controls remain visible in the first screen.

Review fields use a compact two-column arrangement inside each measurement,
while result cards become a single column. Long filenames, units, explanations
and validation messages wrap within their containers. Form fields use 16-pixel
text on mobile, and controls retain practical touch sizes. Desktop/mobile camera
routing is based on device behavior in JavaScript, not the CSS viewport width.

## Material and color system

| Element | Treatment and purpose |
| --- | --- |
| Main canvas | Warm near-white surfaces keep the document and explanations readable |
| Introductory visual | Soft peach/pink gradients create depth without making the reading area busy |
| Primary controls | Charcoal capsules provide a strong action hierarchy |
| Small accents | Lime labels and current-step markers draw attention in limited areas |
| Decorative objects | Green, amber and blue spheres use layered gradients, inset highlights, shadows and translucent outlines |
| Status labels | Separate text and colors distinguish processing, review, flagged and unresolved states |

The decorative spheres and translucent capsule are implemented in CSS. The
curved seam and interface icons use inline SVG. No external illustration files,
3D runtime, WebGL renderer or animation library is required for this layout.
The decoration is marked `aria-hidden` and does not carry result information.

## A focused review and result state

Opening an active report compresses the introductory visual and hides its
decorative content. The available space is given to the original image, editable
fields, progress, and reading content. This keeps the upload landing page
expressive while making review and results easier to scan.

The original OCR output is preserved separately from the user's corrections.
Missing information remains visible. Invalid range bounds receive an inline
message near the affected measurement, and confirmation is required before the
app creates comparisons. Source links and expandable limitations accompany the
educational reading content.

## Accessibility and interaction details

- A skip link, semantic headings, labeled navigation and visible keyboard focus
  support movement through the page.
- Live status regions announce processing and errors without requiring a reload.
- Field errors are shown in text; status meaning does not depend on color alone.
- Reduced-motion preferences disable decorative transitions and animation.
- Camera controls distinguish requesting permission, available preview, capture,
  upload and close. Closing, navigating or hiding the page releases the stream.
- Source photos and form fields use plain surfaces; translucent decoration is
  reserved for the introduction.

These are implemented accommodations and verified interaction checks, not a
claim of a complete external accessibility certification.

The implementation lives in [`index.html`](../web-app/camera_web/templates/index.html),
[`style.css`](../web-app/camera_web/static/style.css) and
[`app.js`](../web-app/camera_web/static/app.js). The screenshots in this document
show the actual application intake page and contain no medical report data.
