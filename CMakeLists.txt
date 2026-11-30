cmake_minimum_required(VERSION 3.25)

project(ml-latency-analyzer
        VERSION 0.5
        DESCRIPTION "Camera based input to photon latency testing for game streaming"
        LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

option(BUILD_TESTS "Build the unit tests" ON)

set(LATENCY_COMPILE_OPTIONS -Wall -Wno-sign-compare)

if(WIN32)
    # The manifest selects Common Controls 6 for the progress window shown when closing during an analysis
    enable_language(RC)
    set(LATENCY_TEST_MANIFEST ${CMAKE_CURRENT_SOURCE_DIR}/app/latency-test.manifest)
    configure_file(app/latency-test.rc.in ${CMAKE_CURRENT_BINARY_DIR}/latency-test.rc @ONLY)
    add_executable(latency-test WIN32 app/main.cpp app/upload_server.cpp app/third_party/qrcodegen/qrcodegen.cpp ${CMAKE_CURRENT_BINARY_DIR}/latency-test.rc)
    set_source_files_properties(${CMAKE_CURRENT_BINARY_DIR}/latency-test.rc PROPERTIES OBJECT_DEPENDS ${LATENCY_TEST_MANIFEST})
    target_link_libraries(latency-test PRIVATE d3d11 d3dcompiler dxgi d2d1 dwrite ws2_32 ole32 uuid comctl32 advapi32 iphlpapi hid)
    target_compile_options(latency-test PRIVATE ${LATENCY_COMPILE_OPTIONS})
    if(MINGW)
        # Link the runtime statically so the exe can be copied to a streaming host on its own.
        target_link_options(latency-test PRIVATE -static)
    endif()
    install(TARGETS latency-test RUNTIME DESTINATION .)

    # The analyzer bundled with Python, numpy and OpenCV into one exe, so hosts need no Python. Not part of the
    # default build because it downloads packages the first time and takes a minute:
    #   ninja -C cmake-build-release latency-analyzer
    add_custom_target(latency-analyzer
            COMMAND powershell -NoProfile -ExecutionPolicy Bypass -File ${CMAKE_CURRENT_SOURCE_DIR}/analyzer/build_exe.ps1
                    -BuildDir ${CMAKE_CURRENT_BINARY_DIR}
            WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}
            COMMENT "Bundling the analyzer into latency-analyzer.exe with PyInstaller"
            VERBATIM)
    install(PROGRAMS ${CMAKE_CURRENT_BINARY_DIR}/latency-analyzer.exe DESTINATION . OPTIONAL)

    # The release zip with both exes, which is what hosts and the Sunshine plugin download:
    #   ninja -C cmake-build-release release-zip
    set(RELEASE_ZIP LatencyAnalyzer-${PROJECT_VERSION}-windows.zip)
    add_custom_target(release-zip
            COMMAND ${CMAKE_COMMAND} -E rm -f ${RELEASE_ZIP}
            COMMAND ${CMAKE_COMMAND} -E tar cf ${RELEASE_ZIP} --format=zip latency-test.exe latency-analyzer.exe
            WORKING_DIRECTORY ${CMAKE_CURRENT_BINARY_DIR}
            COMMENT "Packaging latency-test.exe and latency-analyzer.exe into ${RELEASE_ZIP}"
            VERBATIM)
    add_dependencies(release-zip latency-test latency-analyzer)
endif()

install(FILES
        analyzer/analyze_video.py
        analyzer/report.py
        analyzer/camera_mode.py
        analyzer/camera_timing.py
        analyzer/traces.py
        analyzer/compare.py
        analyzer/phases.py
        analyzer/time_server.py
        README.md
        DESTINATION .)

if(BUILD_TESTS)
    include(FetchContent)
    FetchContent_Declare(googletest
            URL https://github.com/google/googletest/archive/refs/tags/v1.15.2.tar.gz
            DOWNLOAD_EXTRACT_TIMESTAMP ON
            FIND_PACKAGE_ARGS NAMES GTest)
    set(gtest_force_shared_crt ON CACHE BOOL "" FORCE)
    set(INSTALL_GTEST OFF CACHE BOOL "" FORCE)
    FetchContent_MakeAvailable(googletest)

    enable_testing()
    add_executable(test_latency tests/test_pattern.cpp tests/test_clock_sync.cpp tests/test_http.cpp)
    target_include_directories(test_latency PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
    target_link_libraries(test_latency PRIVATE GTest::gtest_main)
    target_compile_options(test_latency PRIVATE ${LATENCY_COMPILE_OPTIONS})
    if(MINGW)
        target_link_options(test_latency PRIVATE -static)
    endif()
    include(GoogleTest)
    gtest_discover_tests(test_latency)
endif()
