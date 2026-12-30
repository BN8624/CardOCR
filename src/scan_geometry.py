"""Research-only PDF image geometry. Call under the application's offline guard.

No text, file names, or image bytes are returned by metadata. Native extraction
requires a single full-page image and exact visual equivalence to native-scale
PDF rendering; otherwise return None. No automatic conversion integration.
"""
from math import isfinite, floor, ceil
from PIL import ImageChops
import pypdfium2 as pdf
import pypdfium2.raw as raw

def scan_metadata(page):
    objects=list(page.get_objects())
    imgs=[o for o in objects if isinstance(o,pdf.PdfImage)]
    result=[]
    for o in imgs:
        m=o.get_metadata()
        result.append(dict(width=int(m.width),height=int(m.height),dpi_x=float(m.horizontal_dpi),
                           dpi_y=float(m.vertical_dpi),bits_per_pixel=int(m.bits_per_pixel)))
    return dict(image_count=len(imgs),object_count=len(objects),rotation=int(page.get_rotation()),images=result)

def native_page_image(page, max_pixels=35_000_000):
    """Return a detached RGB image only if trustworthy, else None.

    Equality of the raw decoded pixels with opaque native-resolution page
    rendering is a conservative visual guard for clipping, masks and overlays,
    not a general assertion about PDF internals. Fail closed on any exception.
    """
    try:
        objects=list(page.get_objects())
        if len(objects)!=1 or not isinstance(objects[0],pdf.PdfImage) or page.get_rotation()!=0:
            return None
        if raw.FPDFPage_GetAnnotCount(page.raw)!=0:return None
        obj=objects[0]
        width,height=page.get_size()
        if width<=0 or height<=0:return None
        box=page.get_bbox()
        m=obj.get_matrix().get()
        target=(width,0,0,height,box[0],box[1])
        if any(not isfinite(x) or abs(x-y)>0.015 for x,y in zip(m,target)):return None
        if any(abs(x-y)>0.015 for x,y in zip(obj.get_bounds(),box)):return None
        w,h=map(int,obj.get_px_size())
        if min(w,h)<=0 or w*h>max_pixels:return None
        sx,sy=w/width,h/height
        if abs(sx-sy)>0.0001:return None
        bitmap=obj.get_bitmap(render=False)
        try:source=bitmap.to_pil().copy()
        finally:bitmap.close()
        if source.mode not in ('L','RGB'):return None
        source=source.convert('RGB')
        if source.size!=(w,h):return None
        bitmap=page.render(scale=sx,may_draw_forms=False)
        try:rendered=bitmap.to_pil().convert('RGB')
        finally:bitmap.close()
        if source.size!=rendered.size or ImageChops.difference(source,rendered).getbbox() is not None:
            return None
        return source
    except Exception:
        return None

def crop_normalized(image, roi):
    """Crop a top-left-origin normalized physical ROI without resampling."""
    x0,y0,x1,y1=map(float,roi)
    if not all(map(isfinite,(x0,y0,x1,y1))) or not (0<=x0<x1<=1 and 0<=y0<y1<=1):
        raise ValueError("invalid normalized ROI")
    w,h=image.size
    return image.crop((max(0,floor(x0*w+1e-8)),max(0,floor(y0*h+1e-8)),
                       min(w,ceil(x1*w-1e-8)),min(h,ceil(y1*h-1e-8))))

def verify_native_blank_roi(page, roi, render_geometry, max_pixels=36_000_000):
    """Strict blank predicate for original, non-deskewed page coordinates only.

    render_geometry must attest the ROI originates in a full-page render with
    no added rotation, deskew, or cropping, and matching PDF bbox. The caller
    must supply that from actual geometry, not inference. Anisotropic native
    sampling is allowed if the image fills the axis-aligned page. Both native
    decoded and at-least-native full-page raster ROI must be uniformly near
    white (all RGB samples identical, >=250), without thresholding or trimming.
    Any uncertainty returns False. No assertion about pre-scan missing ink.
    """
    try:
        g=render_geometry
        if g.get('rotation')!=0 or g.get('deskew_degrees')!=0 or tuple(g.get('crop',()))!=(0,0,0,0):
            return False
        objects=list(page.get_objects())
        if len(objects)!=1 or not isinstance(objects[0],pdf.PdfImage) or page.get_rotation()!=0:
            return False
        if raw.FPDFPage_GetAnnotCount(page.raw)!=0:return False
        obj=objects[0]
        width,height=page.get_size();box=page.get_bbox()
        if width<=0 or height<=0:return False
        if len(g.get('page_bbox',()))!=4 or any(abs(float(x)-y)>1e-5 for x,y in zip(g['page_bbox'],box)):
            return False
        m=obj.get_matrix().get(); target=(width,0,0,height,box[0],box[1])
        if any(not isfinite(x) or abs(x-y)>0.015 for x,y in zip(m,target)):return False
        if any(abs(x-y)>0.015 for x,y in zip(obj.get_bounds(),box)):return False
        clip=raw.FPDFPageObj_GetClipPath(obj.raw)
        if clip and raw.FPDFClipPath_CountPaths(clip)!=-1:return False
        w,h=map(int,obj.get_px_size())
        if min(w,h)<=0 or w*h>max_pixels:return False
        scale=max(w/width,h/height)
        if ceil(width*scale)*ceil(height*scale)>max_pixels:return False
        bitmap=obj.get_bitmap(render=False)
        try:source=bitmap.to_pil().copy()
        finally:bitmap.close()
        if source.mode not in ('L','RGB') or source.size!=(w,h):return False
        def all_white(im):
            extrema=im.convert('RGB').getextrema()
            values=[x for pair in extrema for x in pair]
            return min(values)>=250 and max(values)==min(values)
        if not all_white(crop_normalized(source,roi)):return False
        # Rendered image-object opacity probe catches effective masking, including
        # alpha from a soft mask. Alpha must be fully opaque, not merely white.
        bitmap=obj.get_bitmap(render=True,scale_to_original=True)
        try:
            object_render=bitmap.to_pil()
            if object_render.mode=='RGBA' and object_render.getchannel('A').getextrema()!=(255,255):
                return False
            if object_render.mode not in ('RGB','L','RGBA'):return False
        finally:bitmap.close()
        # Same normalized physical rectangle on the full actual PDF raster,
        # sampled no lower than either native axis. Render all forms so overlays
        # cannot be hidden by our rasterization option.
        bitmap=page.render(scale=scale,may_draw_forms=True)
        try:
            rendered=bitmap.to_pil()
            if rendered.width<w or rendered.height<h:return False
            return all_white(crop_normalized(rendered,roi))
        finally:bitmap.close()
    except Exception:
        return False
