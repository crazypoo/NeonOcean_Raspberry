#include <godot_cpp/classes/ref_counted.hpp>
#include <godot_cpp/classes/viewport.hpp>
#include <godot_cpp/classes/viewport_texture.hpp>
#include <godot_cpp/classes/image.hpp>
#include <godot_cpp/core/class_db.hpp>
#include <godot_cpp/godot.hpp>
#include <algorithm>
#include <cmath>

using namespace godot;

// Optional native synchronous readback. No GL/EGL calls from arbitrary threads.
class NeonLiveCaptureKernel : public RefCounted {
    GDCLASS(NeonLiveCaptureKernel, RefCounted)
protected:
    static void _bind_methods() {
        ClassDB::bind_method(D_METHOD("api_version"), &NeonLiveCaptureKernel::api_version);
        ClassDB::bind_method(D_METHOD("capture_rgb", "viewport", "width", "height"), &NeonLiveCaptureKernel::capture_rgb);
    }
public:
    int api_version() const { return 1; }
    PackedByteArray capture_rgb(Viewport *viewport, int width, int height) {
        if (!viewport || !((width == 320 && height == 180) || (width == 640 && height == 360))) return {};
        Ref<ViewportTexture> texture = viewport->get_texture();
        if (texture.is_null()) return {};
        Ref<Image> image = texture->get_image();
        if (image.is_null() || image->is_empty()) return {};
        const double scale = std::min(double(width) / image->get_width(), double(height) / image->get_height());
        const int w = std::clamp(int(std::round(image->get_width() * scale)), 1, width);
        const int h = std::clamp(int(std::round(image->get_height() * scale)), 1, height);
        image->convert(Image::FORMAT_RGB8);
        image->resize(w, h, Image::INTERPOLATE_BILINEAR);
        if (w != width || h != height) {
            Ref<Image> canvas = Image::create_empty(width, height, false, Image::FORMAT_RGB8);
            if (canvas.is_null()) return {};
            canvas->fill(Color(0, 0, 0, 1));
            canvas->blit_rect(image, Rect2i(0, 0, w, h), Vector2i((width-w)/2, (height-h)/2));
            image = canvas;
        }
        PackedByteArray data = image->get_data();
        return data.size() == int64_t(width)*height*3 ? data : PackedByteArray();
    }
};

static void initialize_liveview(ModuleInitializationLevel level) {
    if (level == MODULE_INITIALIZATION_LEVEL_SCENE) ClassDB::register_class<NeonLiveCaptureKernel>();
}
static void uninitialize_liveview(ModuleInitializationLevel) {}

extern "C" {
GDExtensionBool GDE_EXPORT neon_liveview_init(GDExtensionInterfaceGetProcAddress get_proc_address,
    const GDExtensionClassLibraryPtr library, GDExtensionInitialization *initialization) {
    GDExtensionBinding::InitObject init(get_proc_address, library, initialization);
    init.register_initializer(initialize_liveview);
    init.register_terminator(uninitialize_liveview);
    init.set_minimum_library_initialization_level(MODULE_INITIALIZATION_LEVEL_SCENE);
    return init.init();
}
}
