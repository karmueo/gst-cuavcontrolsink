cmake_minimum_required(VERSION 3.16)
project(gst_cuavcontrolsink LANGUAGES C)

set(LIB_INSTALL_DIR "/opt/nvidia/deepstream/deepstream/lib" CACHE PATH "Library install dir")
set(GST_INSTALL_DIR "/opt/nvidia/deepstream/deepstream/lib/gst-plugins/" CACHE PATH "GStreamer plugin dir")

set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(CMAKE_C_FLAGS "${CMAKE_C_FLAGS} -g -fPIC")

find_package(PkgConfig REQUIRED)
pkg_check_modules(GST REQUIRED gstreamer-1.0)
pkg_check_modules(JSONGLIB REQUIRED json-glib-1.0)

add_library(gst_cuavcontrolsink SHARED gstcuavcontrolsink.c)

target_include_directories(gst_cuavcontrolsink PRIVATE
  /usr/include/gstreamer-1.0
  ${GST_INCLUDE_DIRS}
  ${JSONGLIB_INCLUDE_DIRS}
  ${CMAKE_CURRENT_LIST_DIR}
)

target_link_libraries(gst_cuavcontrolsink PRIVATE
  ${GST_LIBRARIES}
  ${JSONGLIB_LIBRARIES}
)

target_link_options(gst_cuavcontrolsink PRIVATE "-Wl,-no-undefined")

set_target_properties(gst_cuavcontrolsink
  PROPERTIES
    OUTPUT_NAME "cuavcontrolsink"
    POSITION_INDEPENDENT_CODE ON
    INSTALL_RPATH ${LIB_INSTALL_DIR}
)

install(TARGETS gst_cuavcontrolsink LIBRARY DESTINATION ${LIB_INSTALL_DIR})
install(TARGETS gst_cuavcontrolsink LIBRARY DESTINATION ${GST_INSTALL_DIR})
