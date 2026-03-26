#include "gstcuavcontrolsink.h"

#include <arpa/inet.h>
#include <errno.h>
#include <json-glib/json-glib.h>
#include <net/if.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

GST_DEBUG_CATEGORY_STATIC(gst_cuav_control_sink_debug);
#define GST_CAT_DEFAULT gst_cuav_control_sink_debug

#define DEFAULT_TEST_MULTICAST_IP "239.255.88.51"
#define DEFAULT_TEST_MULTICAST_PORT 18003
#define DEFAULT_MSG_TYPE_CTRL 0
#define DEFAULT_CONT_TYPE_SINGLE 0
#define DEFAULT_CONT_SUM_SINGLE 1
#define CUAV_MSG_ID_CMD 0x7101
#define CUAV_MSG_ID_EO_SERVO 0x7204
#define CUAV_MSG_ID_EO_PT 0x7205
#define CUAV_MSG_ID_IR 0x7206

enum
{
    SIGNAL_SEND_SERVO_CONTROL,
    SIGNAL_SEND_VISIBLE_LIGHT_CONTROL,
    SIGNAL_SEND_INFRARED_CONTROL,
    SIGNAL_UPDATE_EO_SYSTEM_STATE,
    LAST_SIGNAL
};

static guint gst_cuav_control_sink_signals[LAST_SIGNAL] = {0};

enum
{
    PROP_0,
    PROP_MULTICAST_IP,
    PROP_PORT,
    PROP_IFACE,
    PROP_TTL,
    PROP_COMPAT_CMD_WRAPPER,
    PROP_DEBUG,
    PROP_PRINT_UPSTREAM_STATE,
    PROP_TX_SYS_ID,
    PROP_TX_DEV_TYPE,
    PROP_TX_DEV_ID,
    PROP_TX_SUBDEV_ID,
    PROP_RX_SYS_ID,
    PROP_RX_DEV_TYPE,
    PROP_RX_DEV_ID,
    PROP_RX_SUBDEV_ID
};

G_DEFINE_TYPE(GstCuavControlSink, gst_cuav_control_sink, GST_TYPE_ELEMENT);

static void gst_cuav_control_sink_set_property(GObject *object,
                                               guint property_id,
                                               const GValue *value,
                                               GParamSpec *pspec);
static void gst_cuav_control_sink_get_property(GObject *object,
                                               guint property_id,
                                               GValue *value,
                                               GParamSpec *pspec);
static void gst_cuav_control_sink_finalize(GObject *object);
static gboolean gst_cuav_control_sink_send_servo_control(GstCuavControlSink *self,
                                                         const GstStructure *payload);
static gboolean gst_cuav_control_sink_send_visible_light_control(GstCuavControlSink *self,
                                                                 const GstStructure *payload);
static gboolean gst_cuav_control_sink_send_infrared_control(GstCuavControlSink *self,
                                                            const GstStructure *payload);
static gboolean gst_cuav_control_sink_update_eo_system_state(GstCuavControlSink *self,
                                                             const GstStructure *payload);

static gint
gst_cuav_get_int(const GstStructure *payload, const gchar *field, gint default_value)
{
    gint value = default_value;

    if (payload)
    {
        gst_structure_get_int(payload, field, &value);
    }

    return value;
}

static gdouble
gst_cuav_get_double(const GstStructure *payload, const gchar *field, gdouble default_value)
{
    gdouble value = default_value;

    if (!payload)
        return value;

    if (gst_structure_has_field_typed(payload, field, G_TYPE_DOUBLE))
    {
        gst_structure_get_double(payload, field, &value);
    }
    else
    {
        gint int_value = 0;
        if (gst_structure_get_int(payload, field, &int_value))
            value = (gdouble)int_value;
    }

    return value;
}

static gint
gst_cuav_clamp_int(gint value, gint min_value, gint max_value)
{
    if (value < min_value)
        return min_value;
    if (value > max_value)
        return max_value;
    return value;
}

static gdouble
gst_cuav_clamp_double(gdouble value, gdouble min_value, gdouble max_value)
{
    if (value < min_value)
        return min_value;
    if (value > max_value)
        return max_value;
    return value;
}

static guint
gst_cuav_fill_common_fields(GstCuavControlSink *self,
                            JsonBuilder *builder,
                            guint direct_msg_id)
{
    struct timeval tv;
    struct tm tm_info;
    guint msg_id = direct_msg_id;
    guint msg_sn = 0;

    gettimeofday(&tv, NULL);
    localtime_r(&tv.tv_sec, &tm_info);

    msg_sn = ++self->msg_sn;
    if (self->compat_cmd_wrapper)
        msg_id = CUAV_MSG_ID_CMD;

    json_builder_set_member_name(builder, "msg_id");
    json_builder_add_int_value(builder, msg_id);
    json_builder_set_member_name(builder, "msg_sn");
    json_builder_add_int_value(builder, msg_sn);
    json_builder_set_member_name(builder, "msg_type");
    json_builder_add_int_value(builder, DEFAULT_MSG_TYPE_CTRL);
    json_builder_set_member_name(builder, "tx_sys_id");
    json_builder_add_int_value(builder, self->tx_sys_id);
    json_builder_set_member_name(builder, "tx_dev_type");
    json_builder_add_int_value(builder, self->tx_dev_type);
    json_builder_set_member_name(builder, "tx_dev_id");
    json_builder_add_int_value(builder, self->tx_dev_id);
    json_builder_set_member_name(builder, "tx_subdev_id");
    json_builder_add_int_value(builder, self->tx_subdev_id);
    json_builder_set_member_name(builder, "rx_sys_id");
    json_builder_add_int_value(builder, self->rx_sys_id);
    json_builder_set_member_name(builder, "rx_dev_type");
    json_builder_add_int_value(builder, self->rx_dev_type);
    json_builder_set_member_name(builder, "rx_dev_id");
    json_builder_add_int_value(builder, self->rx_dev_id);
    json_builder_set_member_name(builder, "rx_subdev_id");
    json_builder_add_int_value(builder, self->rx_subdev_id);
    json_builder_set_member_name(builder, "yr");
    json_builder_add_int_value(builder, tm_info.tm_year + 1900);
    json_builder_set_member_name(builder, "mo");
    json_builder_add_int_value(builder, tm_info.tm_mon + 1);
    json_builder_set_member_name(builder, "dy");
    json_builder_add_int_value(builder, tm_info.tm_mday);
    json_builder_set_member_name(builder, "h");
    json_builder_add_int_value(builder, tm_info.tm_hour);
    json_builder_set_member_name(builder, "min");
    json_builder_add_int_value(builder, tm_info.tm_min);
    json_builder_set_member_name(builder, "sec");
    json_builder_add_int_value(builder, tm_info.tm_sec);
    json_builder_set_member_name(builder, "msec");
    json_builder_add_double_value(builder, tv.tv_usec / 1000.0);
    json_builder_set_member_name(builder, "cont_type");
    json_builder_add_int_value(builder, DEFAULT_CONT_TYPE_SINGLE);
    json_builder_set_member_name(builder, "cont_sum");
    json_builder_add_int_value(builder, DEFAULT_CONT_SUM_SINGLE);

    return msg_id;
}

static gchar *
gst_cuav_generate_json(JsonBuilder *builder)
{
    JsonNode *root = NULL;
    JsonGenerator *generator = NULL;
    gchar *data = NULL;

    root = json_builder_get_root(builder);
    generator = json_generator_new();
    json_generator_set_root(generator, root);
    data = json_generator_to_data(generator, NULL);
    json_node_free(root);
    g_object_unref(generator);
    return data;
}

static gboolean
gst_cuav_control_sink_open_socket(GstCuavControlSink *self)
{
    struct in_addr local_interface;
    guint loop = 1;

    if (self->sockfd >= 0)
        return TRUE;

    self->sockfd = socket(AF_INET, SOCK_DGRAM, 0);
    if (self->sockfd < 0)
    {
        GST_ERROR_OBJECT(self, "Failed to create UDP socket: %s", strerror(errno));
        return FALSE;
    }

    if (setsockopt(self->sockfd, IPPROTO_IP, IP_MULTICAST_TTL, &self->ttl,
                   sizeof(self->ttl)) < 0)
    {
        GST_WARNING_OBJECT(self, "Failed to set multicast TTL: %s", strerror(errno));
    }

    if (setsockopt(self->sockfd, IPPROTO_IP, IP_MULTICAST_LOOP, &loop,
                   sizeof(loop)) < 0)
    {
        GST_WARNING_OBJECT(self, "Failed to enable multicast loopback: %s",
                           strerror(errno));
    }

    if (self->iface && *self->iface)
    {
        struct ifreq ifr;

        memset(&ifr, 0, sizeof(ifr));
        g_strlcpy(ifr.ifr_name, self->iface, IFNAMSIZ);

        if (setsockopt(self->sockfd, SOL_SOCKET, SO_BINDTODEVICE, self->iface,
                       strlen(self->iface)) < 0)
        {
            GST_WARNING_OBJECT(self, "Failed to bind to interface %s: %s",
                               self->iface, strerror(errno));
        }

        if (ioctl(self->sockfd, SIOCGIFADDR, &ifr) == 0)
        {
            local_interface = ((struct sockaddr_in *)&ifr.ifr_addr)->sin_addr;
            if (setsockopt(self->sockfd, IPPROTO_IP, IP_MULTICAST_IF,
                           &local_interface, sizeof(local_interface)) < 0)
            {
                GST_WARNING_OBJECT(self, "Failed to set multicast interface %s: %s",
                                   self->iface, strerror(errno));
            }
        }
        else
        {
            GST_WARNING_OBJECT(self, "Failed to query interface %s address: %s",
                               self->iface, strerror(errno));
        }
    }

    return TRUE;
}

static gboolean
gst_cuav_control_sink_send_payload(GstCuavControlSink *self,
                                   guint logical_msg_id,
                                   gchar *json_data)
{
    struct sockaddr_in dest_addr;
    ssize_t sent = 0;

    if (!json_data)
        return FALSE;

    if (!gst_cuav_control_sink_open_socket(self))
        return FALSE;

    memset(&dest_addr, 0, sizeof(dest_addr));
    dest_addr.sin_family = AF_INET;
    dest_addr.sin_port = htons(self->port);
    if (inet_pton(AF_INET, self->multicast_ip, &dest_addr.sin_addr) != 1)
    {
        GST_ERROR_OBJECT(self, "Invalid multicast ip: %s",
                         self->multicast_ip ? self->multicast_ip : "(null)");
        return FALSE;
    }

    sent = sendto(self->sockfd, json_data, strlen(json_data), 0,
                  (struct sockaddr *)&dest_addr, sizeof(dest_addr));
    if (sent < 0)
    {
        GST_ERROR_OBJECT(self, "sendto failed for msg_id=0x%04X: %s",
                         logical_msg_id, strerror(errno));
        return FALSE;
    }

    if (self->debug)
    {
        g_print("[cuav][control] sent msg_id=0x%04X to %s:%u bytes=%zd payload=%s\n",
                logical_msg_id, self->multicast_ip, self->port, sent, json_data);
        GST_INFO_OBJECT(self, "sent msg_id=0x%04X to %s:%u payload=%s",
                        logical_msg_id, self->multicast_ip, self->port, json_data);
    }
    else
    {
        GST_INFO_OBJECT(self, "sent msg_id=0x%04X to %s:%u",
                        logical_msg_id, self->multicast_ip, self->port);
    }

    return TRUE;
}

static gboolean
gst_cuav_control_sink_send_servo_control(GstCuavControlSink *self,
                                         const GstStructure *payload)
{
    JsonBuilder *builder = NULL;
    gchar *json_data = NULL;
    gboolean result = FALSE;
    gint dev_id = 0;
    gint dev_en = 1;
    gint ctrl_en = 1;
    gint mode_h = 0;
    gint mode_v = 0;
    gint speed_en_h = 1;
    gint speed_h = 20;
    gint speed_en_v = 1;
    gint speed_v = 20;
    gint loc_en_h = 1;
    gdouble loc_h = 180.0;
    gint loc_en_v = 1;
    gdouble loc_v = 10.0;
    gint offset_en = 0;
    gint offset_h = 0;
    gint offset_v = 0;

    g_mutex_lock(&self->lock);

    dev_id = gst_cuav_clamp_int(gst_cuav_get_int(payload, "dev-id", dev_id), 0, 2);
    dev_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "dev-en", dev_en), 0, 1);
    ctrl_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "ctrl-en", ctrl_en), 0, 1);
    mode_h = gst_cuav_clamp_int(gst_cuav_get_int(payload, "mode-h", mode_h), 0, 1);
    mode_v = gst_cuav_clamp_int(gst_cuav_get_int(payload, "mode-v", mode_v), 0, 1);
    speed_en_h = gst_cuav_clamp_int(gst_cuav_get_int(payload, "speed-en-h", speed_en_h), 0, 4);
    speed_h = gst_cuav_clamp_int(gst_cuav_get_int(payload, "speed-h", speed_h), 0, 200);
    speed_en_v = gst_cuav_clamp_int(gst_cuav_get_int(payload, "speed-en-v", speed_en_v), 0, 4);
    speed_v = gst_cuav_clamp_int(gst_cuav_get_int(payload, "speed-v", speed_v), 0, 200);
    loc_en_h = gst_cuav_clamp_int(gst_cuav_get_int(payload, "loc-en-h", loc_en_h), 0, 4);
    loc_h = gst_cuav_clamp_double(gst_cuav_get_double(payload, "loc-h", loc_h), 0.0, 360.0);
    loc_en_v = gst_cuav_clamp_int(gst_cuav_get_int(payload, "loc-en-v", loc_en_v), 0, 4);
    loc_v = gst_cuav_clamp_double(gst_cuav_get_double(payload, "loc-v", loc_v), -90.0, 90.0);
    offset_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "offset-en", offset_en), 0, 4);
    offset_h = gst_cuav_get_int(payload, "offset-h", offset_h);
    offset_v = gst_cuav_get_int(payload, "offset-v", offset_v);

    builder = json_builder_new();
    json_builder_begin_object(builder);
    gst_cuav_fill_common_fields(self, builder, CUAV_MSG_ID_EO_SERVO);
    if (self->compat_cmd_wrapper)
    {
        json_builder_set_member_name(builder, "cmd_id");
        json_builder_add_int_value(builder, CUAV_MSG_ID_EO_SERVO);
        json_builder_set_member_name(builder, "cmd_coef1");
        json_builder_add_int_value(builder, 0);
    }
    json_builder_set_member_name(builder, "dev_id");
    json_builder_add_int_value(builder, dev_id);
    json_builder_set_member_name(builder, "dev_en");
    json_builder_add_int_value(builder, dev_en);
    json_builder_set_member_name(builder, "ctrl_en");
    json_builder_add_int_value(builder, ctrl_en);
    json_builder_set_member_name(builder, "mode_h");
    json_builder_add_int_value(builder, mode_h);
    json_builder_set_member_name(builder, "mode_v");
    json_builder_add_int_value(builder, mode_v);
    json_builder_set_member_name(builder, "speed_en_h");
    json_builder_add_int_value(builder, speed_en_h);
    json_builder_set_member_name(builder, "speed_h");
    json_builder_add_int_value(builder, speed_h);
    json_builder_set_member_name(builder, "speed_en_v");
    json_builder_add_int_value(builder, speed_en_v);
    json_builder_set_member_name(builder, "speed_v");
    json_builder_add_int_value(builder, speed_v);
    json_builder_set_member_name(builder, "loc_en_h");
    json_builder_add_int_value(builder, loc_en_h);
    json_builder_set_member_name(builder, "loc_h");
    json_builder_add_double_value(builder, loc_h);
    json_builder_set_member_name(builder, "loc_en_v");
    json_builder_add_int_value(builder, loc_en_v);
    json_builder_set_member_name(builder, "loc_v");
    json_builder_add_double_value(builder, loc_v);
    json_builder_set_member_name(builder, "offset_en");
    json_builder_add_int_value(builder, offset_en);
    json_builder_set_member_name(builder, "offset_h");
    json_builder_add_int_value(builder, offset_h);
    json_builder_set_member_name(builder, "offset_v");
    json_builder_add_int_value(builder, offset_v);
    json_builder_end_object(builder);

    json_data = gst_cuav_generate_json(builder);
    result = gst_cuav_control_sink_send_payload(self, CUAV_MSG_ID_EO_SERVO, json_data);

    g_free(json_data);
    g_object_unref(builder);
    g_mutex_unlock(&self->lock);
    return result;
}

static gboolean
gst_cuav_control_sink_send_visible_light_control(GstCuavControlSink *self,
                                                 const GstStructure *payload)
{
    JsonBuilder *builder = NULL;
    gchar *json_data = NULL;
    gboolean result = FALSE;
    gint pt_dev_en = 1;
    gint pt_ctrl_en = 1;
    gint pt_fov_en = 1;
    gdouble pt_fov_h = 10.0;
    gdouble pt_fov_v = 7.5;
    gint pt_focal_en = 1;
    gdouble pt_focal = 500.0;
    gint pt_focus_en = 1;
    gint pt_focus = 100;
    gint pt_speed_en = 1;
    gint pt_focus_speed = 5;
    gint pt_bri_en = 1;
    gint pt_bri_ctrs = 50;
    gint pt_ctrs_en = 1;
    gint pt_ctrs = 50;
    gint pt_ofr_en = 0;
    gint pt_ofr = 0;
    gint pt_focus_mode = 1;
    gint pt_zoom = 0;

    g_mutex_lock(&self->lock);

    pt_dev_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "pt-dev-en", pt_dev_en), 0, 1);
    pt_ctrl_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "pt-ctrl-en", pt_ctrl_en), 0, 1);
    pt_fov_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "pt-fov-en", pt_fov_en), 0, 2);
    pt_fov_h = gst_cuav_get_double(payload, "pt-fov-h", pt_fov_h);
    pt_fov_v = gst_cuav_get_double(payload, "pt-fov-v", pt_fov_v);
    pt_focal_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "pt-focal-en", pt_focal_en), 0, 4);
    pt_focal = gst_cuav_get_double(payload, "pt-focal", pt_focal);
    pt_focus_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "pt-focus-en", pt_focus_en), 0, 4);
    pt_focus = gst_cuav_get_int(payload, "pt-focus", pt_focus);
    pt_speed_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "pt-speed-en", pt_speed_en), 0, 4);
    pt_focus_speed = gst_cuav_get_int(payload, "pt-focus-speed", pt_focus_speed);
    pt_bri_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "pt-bri-en", pt_bri_en), 0, 4);
    pt_bri_ctrs = gst_cuav_get_int(payload, "pt-bri-ctrs", pt_bri_ctrs);
    pt_ctrs_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "pt-ctrs-en", pt_ctrs_en), 0, 4);
    pt_ctrs = gst_cuav_get_int(payload, "pt-ctrs", pt_ctrs);
    pt_ofr_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "pt-ofr-en", pt_ofr_en), 0, 2);
    pt_ofr = gst_cuav_clamp_int(gst_cuav_get_int(payload, "pt-ofr", pt_ofr), 0, 100);
    pt_focus_mode = gst_cuav_clamp_int(gst_cuav_get_int(payload, "pt-focus-mode", pt_focus_mode), 0, 2);
    pt_zoom = gst_cuav_clamp_int(gst_cuav_get_int(payload, "pt-zoom", pt_zoom), 0, 2);

    builder = json_builder_new();
    json_builder_begin_object(builder);
    gst_cuav_fill_common_fields(self, builder, CUAV_MSG_ID_EO_PT);
    if (self->compat_cmd_wrapper)
    {
        json_builder_set_member_name(builder, "cmd_id");
        json_builder_add_int_value(builder, CUAV_MSG_ID_EO_PT);
        json_builder_set_member_name(builder, "cmd_coef1");
        json_builder_add_int_value(builder, 0);
    }
    json_builder_set_member_name(builder, "pt_dev_en");
    json_builder_add_int_value(builder, pt_dev_en);
    json_builder_set_member_name(builder, "pt_ctrl_en");
    json_builder_add_int_value(builder, pt_ctrl_en);
    json_builder_set_member_name(builder, "pt_fov_en");
    json_builder_add_int_value(builder, pt_fov_en);
    json_builder_set_member_name(builder, "pt_fov_h");
    json_builder_add_double_value(builder, pt_fov_h);
    json_builder_set_member_name(builder, "pt_fov_v");
    json_builder_add_double_value(builder, pt_fov_v);
    json_builder_set_member_name(builder, "pt_focal_en");
    json_builder_add_int_value(builder, pt_focal_en);
    json_builder_set_member_name(builder, "pt_focal");
    json_builder_add_double_value(builder, pt_focal);
    json_builder_set_member_name(builder, "pt_focus_en");
    json_builder_add_int_value(builder, pt_focus_en);
    json_builder_set_member_name(builder, "pt_focus");
    json_builder_add_int_value(builder, pt_focus);
    json_builder_set_member_name(builder, "pt_speed_en");
    json_builder_add_int_value(builder, pt_speed_en);
    json_builder_set_member_name(builder, "pt_focus_speed");
    json_builder_add_int_value(builder, pt_focus_speed);
    json_builder_set_member_name(builder, "pt_bri_en");
    json_builder_add_int_value(builder, pt_bri_en);
    json_builder_set_member_name(builder, "pt_bri_ctrs");
    json_builder_add_int_value(builder, pt_bri_ctrs);
    json_builder_set_member_name(builder, "pt_ctrs_en");
    json_builder_add_int_value(builder, pt_ctrs_en);
    json_builder_set_member_name(builder, "pt_ctrs");
    json_builder_add_int_value(builder, pt_ctrs);
    json_builder_set_member_name(builder, "pt_ofr_en");
    json_builder_add_int_value(builder, pt_ofr_en);
    json_builder_set_member_name(builder, "pt_ofr");
    json_builder_add_int_value(builder, pt_ofr);
    json_builder_set_member_name(builder, "pt_focus_mode");
    json_builder_add_int_value(builder, pt_focus_mode);
    json_builder_set_member_name(builder, "pt_zoom");
    json_builder_add_int_value(builder, pt_zoom);
    json_builder_end_object(builder);

    json_data = gst_cuav_generate_json(builder);
    result = gst_cuav_control_sink_send_payload(self, CUAV_MSG_ID_EO_PT, json_data);

    g_free(json_data);
    g_object_unref(builder);
    g_mutex_unlock(&self->lock);
    return result;
}

static gboolean
gst_cuav_control_sink_send_infrared_control(GstCuavControlSink *self,
                                            const GstStructure *payload)
{
    JsonBuilder *builder = NULL;
    gchar *json_data = NULL;
    gboolean result = FALSE;
    gint ir_dev_en = 1;
    gint ir_ctrl_en = 1;
    gint ir_fov_en = 0;
    gdouble ir_fov_h = 0.0;
    gdouble ir_fov_v = 0.0;
    gint ir_focal_en = 1;
    gdouble ir_focal = 900.0;
    gint ir_focus_en = 0;
    gint ir_focus = 5;
    gint ir_speed_en = 0;
    gint ir_focus_speed = 0;
    gint ir_bri_en = 0;
    gint ir_bri_ctrs = 0;
    gint ir_ctrs_en = 0;
    gint ir_ctrs = 0;
    gint ir_focus_mode = 0;
    gint ir_zoom = 0;

    g_mutex_lock(&self->lock);

    ir_dev_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "ir-dev-en", ir_dev_en), 0, 1);
    ir_ctrl_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "ir-ctrl-en", ir_ctrl_en), 0, 1);
    ir_fov_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "ir-fov-en", ir_fov_en), 0, 2);
    ir_fov_h = gst_cuav_get_double(payload, "ir-fov-h", ir_fov_h);
    ir_fov_v = gst_cuav_get_double(payload, "ir-fov-v", ir_fov_v);
    ir_focal_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "ir-focal-en", ir_focal_en), 0, 4);
    ir_focal = gst_cuav_get_double(payload, "ir-focal", ir_focal);
    ir_focus_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "ir-focus-en", ir_focus_en), 0, 4);
    ir_focus = gst_cuav_get_int(payload, "ir-focus", ir_focus);
    ir_speed_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "ir-speed-en", ir_speed_en), 0, 4);
    ir_focus_speed = gst_cuav_get_int(payload, "ir-focus-speed", ir_focus_speed);
    ir_bri_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "ir-bri-en", ir_bri_en), 0, 1);
    ir_bri_ctrs = gst_cuav_get_int(payload, "ir-bri-ctrs", ir_bri_ctrs);
    ir_ctrs_en = gst_cuav_clamp_int(gst_cuav_get_int(payload, "ir-ctrs-en", ir_ctrs_en), 0, 1);
    ir_ctrs = gst_cuav_get_int(payload, "ir-ctrs", ir_ctrs);
    ir_focus_mode = gst_cuav_clamp_int(gst_cuav_get_int(payload, "ir-focus-mode", ir_focus_mode), 0, 2);
    ir_zoom = gst_cuav_clamp_int(gst_cuav_get_int(payload, "ir-zoom", ir_zoom), 0, 2);

    builder = json_builder_new();
    json_builder_begin_object(builder);
    gst_cuav_fill_common_fields(self, builder, CUAV_MSG_ID_IR);
    if (self->compat_cmd_wrapper)
    {
        json_builder_set_member_name(builder, "cmd_id");
        json_builder_add_int_value(builder, CUAV_MSG_ID_IR);
        json_builder_set_member_name(builder, "cmd_coef1");
        json_builder_add_int_value(builder, 0);
    }
    json_builder_set_member_name(builder, "ir_dev_en");
    json_builder_add_int_value(builder, ir_dev_en);
    json_builder_set_member_name(builder, "ir_ctrl_en");
    json_builder_add_int_value(builder, ir_ctrl_en);
    json_builder_set_member_name(builder, "ir_fov_en");
    json_builder_add_int_value(builder, ir_fov_en);
    json_builder_set_member_name(builder, "ir_fov_h");
    json_builder_add_double_value(builder, ir_fov_h);
    json_builder_set_member_name(builder, "ir_fov_v");
    json_builder_add_double_value(builder, ir_fov_v);
    json_builder_set_member_name(builder, "ir_focal_en");
    json_builder_add_int_value(builder, ir_focal_en);
    json_builder_set_member_name(builder, "ir_focal");
    json_builder_add_double_value(builder, ir_focal);
    json_builder_set_member_name(builder, "ir_focus_en");
    json_builder_add_int_value(builder, ir_focus_en);
    json_builder_set_member_name(builder, "ir_focus");
    json_builder_add_int_value(builder, ir_focus);
    json_builder_set_member_name(builder, "ir_speed_en");
    json_builder_add_int_value(builder, ir_speed_en);
    json_builder_set_member_name(builder, "ir_focus_speed");
    json_builder_add_int_value(builder, ir_focus_speed);
    json_builder_set_member_name(builder, "ir_bri_en");
    json_builder_add_int_value(builder, ir_bri_en);
    json_builder_set_member_name(builder, "ir_bri_ctrs");
    json_builder_add_int_value(builder, ir_bri_ctrs);
    json_builder_set_member_name(builder, "ir_ctrs_en");
    json_builder_add_int_value(builder, ir_ctrs_en);
    json_builder_set_member_name(builder, "ir_ctrs");
    json_builder_add_int_value(builder, ir_ctrs);
    json_builder_set_member_name(builder, "ir_focus_mode");
    json_builder_add_int_value(builder, ir_focus_mode);
    json_builder_set_member_name(builder, "ir_zoom");
    json_builder_add_int_value(builder, ir_zoom);
    json_builder_end_object(builder);

    json_data = gst_cuav_generate_json(builder);
    result = gst_cuav_control_sink_send_payload(self, CUAV_MSG_ID_IR, json_data);

    g_free(json_data);
    g_object_unref(builder);
    g_mutex_unlock(&self->lock);
    return result;
}

static gboolean
gst_cuav_control_sink_update_eo_system_state(GstCuavControlSink *self,
                                             const GstStructure *payload)
{
    if (!self || !payload)
        return FALSE;

    g_mutex_lock(&self->lock);
    self->eo_state_valid = TRUE;
    self->eo_state_updated_at_us =
        (gint64)gst_cuav_get_double(payload, "updated-at-us", 0.0);
    self->eo_st_loc_h = gst_cuav_get_double(payload, "st-loc-h", 0.0);
    self->eo_st_loc_v = gst_cuav_get_double(payload, "st-loc-v", 0.0);
    self->eo_pt_focal = gst_cuav_get_double(payload, "pt-focal", 0.0);
    self->eo_pt_focus = (guint)gst_cuav_get_int(payload, "pt-focus", 0);
    self->eo_ir_focal = gst_cuav_get_double(payload, "ir-focal", 0.0);
    self->eo_ir_focus = (guint)gst_cuav_get_int(payload, "ir-focus", 0);
    self->eo_sv_stat = (guint)gst_cuav_get_int(payload, "sv-stat", 0);
    self->eo_trk_dev = (guint)gst_cuav_get_int(payload, "trk-dev", 0);
    self->eo_trk_stat = (guint)gst_cuav_get_int(payload, "trk-stat", 0);
    g_mutex_unlock(&self->lock);

    if (self->print_upstream_state)
    {
        g_print("[cuav][control][state] st_loc_h=%.2f st_loc_v=%.2f pt_focal=%.1f pt_focus=%u ir_focal=%.1f ir_focus=%u sv_stat=%u trk_dev=%u trk_stat=%u\n",
                self->eo_st_loc_h, self->eo_st_loc_v, self->eo_pt_focal,
                self->eo_pt_focus, self->eo_ir_focal, self->eo_ir_focus,
                self->eo_sv_stat, self->eo_trk_dev, self->eo_trk_stat);
    }

    return TRUE;
}

static void
gst_cuav_control_sink_class_init(GstCuavControlSinkClass *klass)
{
    GObjectClass *gobject_class = G_OBJECT_CLASS(klass);
    GstElementClass *gstelement_class = GST_ELEMENT_CLASS(klass);

    gobject_class->set_property = gst_cuav_control_sink_set_property;
    gobject_class->get_property = gst_cuav_control_sink_get_property;
    gobject_class->finalize = gst_cuav_control_sink_finalize;

    klass->send_servo_control = gst_cuav_control_sink_send_servo_control;
    klass->send_visible_light_control =
        gst_cuav_control_sink_send_visible_light_control;
    klass->send_infrared_control =
        gst_cuav_control_sink_send_infrared_control;
    klass->update_eo_system_state =
        gst_cuav_control_sink_update_eo_system_state;

    gst_element_class_set_details_simple(
        gstelement_class, "C-UAV Control Sink", "Generic",
        "Send C-UAV control JSON packets over UDP multicast",
        "OpenAI");

    g_object_class_install_property(
        gobject_class, PROP_MULTICAST_IP,
        g_param_spec_string("multicast-ip", "Multicast IP",
                            "Multicast destination IP",
                            DEFAULT_TEST_MULTICAST_IP,
                            G_PARAM_READWRITE | G_PARAM_STATIC_STRINGS));
    g_object_class_install_property(
        gobject_class, PROP_PORT,
        g_param_spec_uint("port", "Multicast Port",
                          "Multicast destination port", 1, 65535,
                          DEFAULT_TEST_MULTICAST_PORT,
                          G_PARAM_READWRITE | G_PARAM_STATIC_STRINGS));
    g_object_class_install_property(
        gobject_class, PROP_IFACE,
        g_param_spec_string("iface", "Interface",
                            "Outgoing interface name", NULL,
                            G_PARAM_READWRITE | G_PARAM_STATIC_STRINGS));
    g_object_class_install_property(
        gobject_class, PROP_TTL,
        g_param_spec_uint("ttl", "TTL", "Multicast TTL", 1, 255, 1,
                          G_PARAM_READWRITE | G_PARAM_STATIC_STRINGS));
    g_object_class_install_property(
        gobject_class, PROP_COMPAT_CMD_WRAPPER,
        g_param_spec_boolean("compat-cmd-wrapper", "Compat Wrapper",
                             "Use 0x7101 + cmd_id wrapper", FALSE,
                             G_PARAM_READWRITE | G_PARAM_STATIC_STRINGS));
    g_object_class_install_property(
        gobject_class, PROP_DEBUG,
        g_param_spec_boolean("debug", "Debug", "Enable debug payload logs",
                             FALSE, G_PARAM_READWRITE | G_PARAM_STATIC_STRINGS));
    g_object_class_install_property(
        gobject_class, PROP_PRINT_UPSTREAM_STATE,
        g_param_spec_boolean("print-upstream-state", "Print Upstream State",
                             "Print udpjsonmeta state forwarded from deepstream-app",
                             FALSE, G_PARAM_READWRITE | G_PARAM_STATIC_STRINGS));
    g_object_class_install_property(
        gobject_class, PROP_TX_SYS_ID,
        g_param_spec_uint("tx-sys-id", "TX System ID", "Sender system id",
                          0, 65535, 999, G_PARAM_READWRITE | G_PARAM_STATIC_STRINGS));
    g_object_class_install_property(
        gobject_class, PROP_TX_DEV_TYPE,
        g_param_spec_uint("tx-dev-type", "TX Device Type", "Sender device type",
                          0, 65535, 1, G_PARAM_READWRITE | G_PARAM_STATIC_STRINGS));
    g_object_class_install_property(
        gobject_class, PROP_TX_DEV_ID,
        g_param_spec_uint("tx-dev-id", "TX Device ID", "Sender device id",
                          0, 65535, 999, G_PARAM_READWRITE | G_PARAM_STATIC_STRINGS));
    g_object_class_install_property(
        gobject_class, PROP_TX_SUBDEV_ID,
        g_param_spec_uint("tx-subdev-id", "TX Sub Device ID", "Sender sub device id",
                          0, 65535, 999, G_PARAM_READWRITE | G_PARAM_STATIC_STRINGS));
    g_object_class_install_property(
        gobject_class, PROP_RX_SYS_ID,
        g_param_spec_uint("rx-sys-id", "RX System ID", "Receiver system id",
                          0, 65535, 999, G_PARAM_READWRITE | G_PARAM_STATIC_STRINGS));
    g_object_class_install_property(
        gobject_class, PROP_RX_DEV_TYPE,
        g_param_spec_uint("rx-dev-type", "RX Device Type", "Receiver device type",
                          0, 65535, 1, G_PARAM_READWRITE | G_PARAM_STATIC_STRINGS));
    g_object_class_install_property(
        gobject_class, PROP_RX_DEV_ID,
        g_param_spec_uint("rx-dev-id", "RX Device ID", "Receiver device id",
                          0, 65535, 999, G_PARAM_READWRITE | G_PARAM_STATIC_STRINGS));
    g_object_class_install_property(
        gobject_class, PROP_RX_SUBDEV_ID,
        g_param_spec_uint("rx-subdev-id", "RX Sub Device ID", "Receiver sub device id",
                          0, 65535, 999, G_PARAM_READWRITE | G_PARAM_STATIC_STRINGS));

    gst_cuav_control_sink_signals[SIGNAL_SEND_SERVO_CONTROL] =
        g_signal_new("send-servo-control",
                     G_TYPE_FROM_CLASS(klass),
                     G_SIGNAL_RUN_LAST | G_SIGNAL_ACTION,
                     G_STRUCT_OFFSET(GstCuavControlSinkClass, send_servo_control),
                     NULL, NULL, g_cclosure_marshal_generic,
                     G_TYPE_BOOLEAN, 1, GST_TYPE_STRUCTURE);

    gst_cuav_control_sink_signals[SIGNAL_SEND_VISIBLE_LIGHT_CONTROL] =
        g_signal_new("send-visible-light-control",
                     G_TYPE_FROM_CLASS(klass),
                     G_SIGNAL_RUN_LAST | G_SIGNAL_ACTION,
                     G_STRUCT_OFFSET(GstCuavControlSinkClass, send_visible_light_control),
                     NULL, NULL, g_cclosure_marshal_generic,
                     G_TYPE_BOOLEAN, 1, GST_TYPE_STRUCTURE);

    gst_cuav_control_sink_signals[SIGNAL_SEND_INFRARED_CONTROL] =
        g_signal_new("send-infrared-control",
                     G_TYPE_FROM_CLASS(klass),
                     G_SIGNAL_RUN_LAST | G_SIGNAL_ACTION,
                     G_STRUCT_OFFSET(GstCuavControlSinkClass, send_infrared_control),
                     NULL, NULL, g_cclosure_marshal_generic,
                     G_TYPE_BOOLEAN, 1, GST_TYPE_STRUCTURE);

    gst_cuav_control_sink_signals[SIGNAL_UPDATE_EO_SYSTEM_STATE] =
        g_signal_new("update-eo-system-state",
                     G_TYPE_FROM_CLASS(klass),
                     G_SIGNAL_RUN_LAST | G_SIGNAL_ACTION,
                     G_STRUCT_OFFSET(GstCuavControlSinkClass, update_eo_system_state),
                     NULL, NULL, g_cclosure_marshal_generic,
                     G_TYPE_BOOLEAN, 1, GST_TYPE_STRUCTURE);
}

static void
gst_cuav_control_sink_init(GstCuavControlSink *self)
{
    self->multicast_ip = g_strdup(DEFAULT_TEST_MULTICAST_IP);
    self->port = DEFAULT_TEST_MULTICAST_PORT;
    self->iface = NULL;
    self->ttl = 1;
    self->compat_cmd_wrapper = FALSE;
    self->debug = FALSE;
    self->print_upstream_state = FALSE;
    self->tx_sys_id = 999;
    self->tx_dev_type = 1;
    self->tx_dev_id = 999;
    self->tx_subdev_id = 999;
    self->rx_sys_id = 999;
    self->rx_dev_type = 1;
    self->rx_dev_id = 999;
    self->rx_subdev_id = 999;
    self->eo_state_valid = FALSE;
    self->eo_state_updated_at_us = 0;
    self->eo_st_loc_h = 0.0;
    self->eo_st_loc_v = 0.0;
    self->eo_pt_focal = 0.0;
    self->eo_pt_focus = 0;
    self->eo_ir_focal = 0.0;
    self->eo_ir_focus = 0;
    self->eo_sv_stat = 0;
    self->eo_trk_dev = 0;
    self->eo_trk_stat = 0;
    self->sockfd = -1;
    self->msg_sn = 0;
    g_mutex_init(&self->lock);
}

static void
gst_cuav_control_sink_finalize(GObject *object)
{
    GstCuavControlSink *self = GST_CUAV_CONTROL_SINK(object);

    if (self->sockfd >= 0)
    {
        close(self->sockfd);
        self->sockfd = -1;
    }

    g_free(self->multicast_ip);
    g_free(self->iface);
    g_mutex_clear(&self->lock);

    G_OBJECT_CLASS(gst_cuav_control_sink_parent_class)->finalize(object);
}

static void
gst_cuav_control_sink_set_property(GObject *object,
                                   guint property_id,
                                   const GValue *value,
                                   GParamSpec *pspec)
{
    GstCuavControlSink *self = GST_CUAV_CONTROL_SINK(object);

    switch (property_id)
    {
    case PROP_MULTICAST_IP:
        g_free(self->multicast_ip);
        self->multicast_ip = g_value_dup_string(value);
        break;
    case PROP_PORT:
        self->port = g_value_get_uint(value);
        break;
    case PROP_IFACE:
        g_free(self->iface);
        self->iface = g_value_dup_string(value);
        break;
    case PROP_TTL:
        self->ttl = g_value_get_uint(value);
        break;
    case PROP_COMPAT_CMD_WRAPPER:
        self->compat_cmd_wrapper = g_value_get_boolean(value);
        break;
    case PROP_DEBUG:
        self->debug = g_value_get_boolean(value);
        break;
    case PROP_PRINT_UPSTREAM_STATE:
        self->print_upstream_state = g_value_get_boolean(value);
        break;
    case PROP_TX_SYS_ID:
        self->tx_sys_id = g_value_get_uint(value);
        break;
    case PROP_TX_DEV_TYPE:
        self->tx_dev_type = g_value_get_uint(value);
        break;
    case PROP_TX_DEV_ID:
        self->tx_dev_id = g_value_get_uint(value);
        break;
    case PROP_TX_SUBDEV_ID:
        self->tx_subdev_id = g_value_get_uint(value);
        break;
    case PROP_RX_SYS_ID:
        self->rx_sys_id = g_value_get_uint(value);
        break;
    case PROP_RX_DEV_TYPE:
        self->rx_dev_type = g_value_get_uint(value);
        break;
    case PROP_RX_DEV_ID:
        self->rx_dev_id = g_value_get_uint(value);
        break;
    case PROP_RX_SUBDEV_ID:
        self->rx_subdev_id = g_value_get_uint(value);
        break;
    default:
        G_OBJECT_WARN_INVALID_PROPERTY_ID(object, property_id, pspec);
        break;
    }
}

static void
gst_cuav_control_sink_get_property(GObject *object,
                                   guint property_id,
                                   GValue *value,
                                   GParamSpec *pspec)
{
    GstCuavControlSink *self = GST_CUAV_CONTROL_SINK(object);

    switch (property_id)
    {
    case PROP_MULTICAST_IP:
        g_value_set_string(value, self->multicast_ip);
        break;
    case PROP_PORT:
        g_value_set_uint(value, self->port);
        break;
    case PROP_IFACE:
        g_value_set_string(value, self->iface);
        break;
    case PROP_TTL:
        g_value_set_uint(value, self->ttl);
        break;
    case PROP_COMPAT_CMD_WRAPPER:
        g_value_set_boolean(value, self->compat_cmd_wrapper);
        break;
    case PROP_DEBUG:
        g_value_set_boolean(value, self->debug);
        break;
    case PROP_PRINT_UPSTREAM_STATE:
        g_value_set_boolean(value, self->print_upstream_state);
        break;
    case PROP_TX_SYS_ID:
        g_value_set_uint(value, self->tx_sys_id);
        break;
    case PROP_TX_DEV_TYPE:
        g_value_set_uint(value, self->tx_dev_type);
        break;
    case PROP_TX_DEV_ID:
        g_value_set_uint(value, self->tx_dev_id);
        break;
    case PROP_TX_SUBDEV_ID:
        g_value_set_uint(value, self->tx_subdev_id);
        break;
    case PROP_RX_SYS_ID:
        g_value_set_uint(value, self->rx_sys_id);
        break;
    case PROP_RX_DEV_TYPE:
        g_value_set_uint(value, self->rx_dev_type);
        break;
    case PROP_RX_DEV_ID:
        g_value_set_uint(value, self->rx_dev_id);
        break;
    case PROP_RX_SUBDEV_ID:
        g_value_set_uint(value, self->rx_subdev_id);
        break;
    default:
        G_OBJECT_WARN_INVALID_PROPERTY_ID(object, property_id, pspec);
        break;
    }
}

static gboolean
gst_cuav_control_sink_plugin_init(GstPlugin *plugin)
{
    GST_DEBUG_CATEGORY_INIT(gst_cuav_control_sink_debug, "cuavcontrolsink", 0,
                            "C-UAV control sender plugin");
    return gst_element_register(plugin, "cuavcontrolsink", GST_RANK_PRIMARY,
                                GST_TYPE_CUAV_CONTROL_SINK);
}

#ifndef PACKAGE
#define PACKAGE "cuavcontrolsink"
#endif

GST_PLUGIN_DEFINE(GST_VERSION_MAJOR,
                  GST_VERSION_MINOR,
                  cuavcontrolsink,
                  "C-UAV control sender plugin",
                  gst_cuav_control_sink_plugin_init,
                  "1.0",
                  "LGPL",
                  "deepstream-app-custom",
                  "https://openai.com")
