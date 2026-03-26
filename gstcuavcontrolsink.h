#ifndef __GST_CUAV_CONTROL_SINK_H__
#define __GST_CUAV_CONTROL_SINK_H__

#include <gst/gst.h>

G_BEGIN_DECLS

#define GST_TYPE_CUAV_CONTROL_SINK (gst_cuav_control_sink_get_type())
#define GST_CUAV_CONTROL_SINK(obj) (G_TYPE_CHECK_INSTANCE_CAST((obj), GST_TYPE_CUAV_CONTROL_SINK, GstCuavControlSink))
#define GST_CUAV_CONTROL_SINK_CLASS(klass) (G_TYPE_CHECK_CLASS_CAST((klass), GST_TYPE_CUAV_CONTROL_SINK, GstCuavControlSinkClass))
#define GST_IS_CUAV_CONTROL_SINK(obj) (G_TYPE_CHECK_INSTANCE_TYPE((obj), GST_TYPE_CUAV_CONTROL_SINK))
#define GST_IS_CUAV_CONTROL_SINK_CLASS(klass) (G_TYPE_CHECK_CLASS_TYPE((klass), GST_TYPE_CUAV_CONTROL_SINK))

typedef struct _GstCuavControlSink GstCuavControlSink;
typedef struct _GstCuavControlSinkClass GstCuavControlSinkClass;

struct _GstCuavControlSink
{
    GstElement parent;

    gchar *multicast_ip;
    guint port;
    gchar *iface;
    guint ttl;
    gboolean compat_cmd_wrapper;
    gboolean debug;
    gboolean print_upstream_state;
    guint tx_sys_id;
    guint tx_dev_type;
    guint tx_dev_id;
    guint tx_subdev_id;
    guint rx_sys_id;
    guint rx_dev_type;
    guint rx_dev_id;
    guint rx_subdev_id;
    gboolean eo_state_valid;
    gint64 eo_state_updated_at_us;
    gdouble eo_st_loc_h;
    gdouble eo_st_loc_v;
    gdouble eo_pt_focal;
    guint eo_pt_focus;
    gdouble eo_ir_focal;
    guint eo_ir_focus;
    guint eo_sv_stat;
    guint eo_trk_dev;
    guint eo_trk_stat;

    gint sockfd;
    guint msg_sn;
    GMutex lock;
};

struct _GstCuavControlSinkClass
{
    GstElementClass parent_class;

    gboolean (*send_servo_control)(GstCuavControlSink *self,
                                   const GstStructure *payload);
    gboolean (*send_visible_light_control)(GstCuavControlSink *self,
                                           const GstStructure *payload);
    gboolean (*send_infrared_control)(GstCuavControlSink *self,
                                      const GstStructure *payload);
    gboolean (*update_eo_system_state)(GstCuavControlSink *self,
                                       const GstStructure *payload);
};

GType gst_cuav_control_sink_get_type(void);

G_END_DECLS

#endif /* __GST_CUAV_CONTROL_SINK_H__ */
