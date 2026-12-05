file(GLOB nimble_cpp_sources "${CMAKE_CURRENT_LIST_DIR}/src/*.cpp")
idf_component_register(SRCS ${nimble_cpp_sources} INCLUDE_DIRS "src" REQUIRES bt nvs_flash esp_timer arduino-esp32)

