# SPDX-License-Identifier: GPL-3.0-or-later
cmake_minimum_required(VERSION 3.25)
project(nectarlink_static_qt LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
find_package(Qt6 6.12.0 EXACT REQUIRED COMPONENTS Widgets Quick QuickControls2 Svg WaylandClient QmlImportScanner)
qt_standard_project_setup(REQUIRES 6.12)
get_target_property(qt_core_type Qt6::Core TYPE)
if(NOT qt_core_type STREQUAL "STATIC_LIBRARY")
    message(FATAL_ERROR "NectarLink's static Qt build requires static Qt libraries")
endif()
if(NOT EXISTS "${IMPORTS_QML}")
    message(FATAL_ERROR "IMPORTS_QML must name the generated Qt module imports")
endif()

# Let Qt resolve its own plugin and library dependencies. The resulting link
# command and plugin initializer objects are also used by the Rust executable.
qt_add_executable(nectarlink_static_qt main.cpp)
set_source_files_properties("${IMPORTS_QML}" PROPERTIES QT_RESOURCE_ALIAS Imports.qml)
qt_add_qml_module(nectarlink_static_qt
    URI Nectarlink.StaticImports
    QML_FILES "${IMPORTS_QML}"
)
target_link_libraries(nectarlink_static_qt PRIVATE
    Qt6::Widgets Qt6::Quick Qt6::QuickControls2 Qt6::Svg Qt6::WaylandClient
)
qt_import_plugins(nectarlink_static_qt
    INCLUDE_BY_TYPE platforms
        Qt6::QXcbIntegrationPlugin
        Qt6::QWaylandIntegrationPlugin
        Qt6::QOffscreenIntegrationPlugin
    INCLUDE Qt6::QIbusPlatformInputContextPlugin
)
qt_import_qml_plugins(nectarlink_static_qt)
