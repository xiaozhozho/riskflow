import pyecharts.options as opts
from abc import abstractmethod, ABCMeta
from pyecharts.components import Table
from pyecharts.charts import Bar, Line, HeatMap, Page, Map, Funnel, Tree
from pyecharts.commons.utils import JsCode
from pyecharts.globals import ThemeType, CurrentConfig, NotebookType
from pandas import DataFrame


class EChart(object):
    """ abstractmethod of pyecharts object """
    __metaclass__ = ABCMeta

    @abstractmethod
    def __init__(self, data: DataFrame, title: str, subtitle: str) -> None:
        pass

    def init(self):
        CurrentConfig.NOTEBOOK_TYPE = NotebookType.JUPYTER_LAB
        CurrentConfig.ONLINE_HOST
        self.chart.load_javascript()
        return self

    def show(self):
        return self.chart.render_notebook()

    def save(self, html):
        self.chart.load_javascript()
        return self.chart.render(html)


class ETable(EChart):
    """ pyecharts Table object """
    def __init__(self, data, title, subtitle='') -> None:
        self.data = data
        self.title = title
        self.subtitle = subtitle
        self.chart = Table()
        self.headers = data.columns.to_list()
        self.rows = list(data.values)
        self.chart.add(self.headers, self.rows)
        self.chart.set_global_opts({"title": self.title, "subtitle": self.subtitle})


class EBar(EChart):
    """pyecharts Bar object"""
    def __init__(self, data, title, subtitle) -> None:
        self.chart = Bar({"theme": ThemeType.MACARONS})
        self.axis = [(label, series.astype(str).to_list()) for (label, series) in data.items()]

        for i in range(len(self.axis)):
            if i == 0:
                self.chart.add_xaxis(self.axis[i][1])
            else:
                self.chart.add_yaxis(*self.axis[i])

        self.chart.set_global_opts(
            title_opts=opts.TitleOpts(title=title, subtitle=subtitle),
            tooltip_opts=opts.TooltipOpts(trigger="axis"),
            xaxis_opts=opts.AxisOpts(type_="category", boundary_gap=True),
        )


class ELine(EChart):
    """ pyehcarts Line object"""
    def __init__(self, data, title, subtitle, x_name='X', y_name='Y', benchmark=None) -> None:
        theme = {"theme": ThemeType.MACARONS}
        self.edata = data
        self.chart = Line(theme)
        self.axis = [(label, series.astype(str).to_list()) for (label, series) in data.items()]

        for i in range(len(self.axis)):
            if i == 0:
                self.chart.add_xaxis(xaxis_data=self.axis[i][1])
            else:
                self.chart.add_yaxis(
                    series_name=self.axis[i][0],
                    is_smooth=True,
                    y_axis=self.axis[i][1],
                    label_opts=opts.LabelOpts(is_show=True),
                    linestyle_opts=opts.LineStyleOpts(width=1),
                )

        if benchmark is not None:
            self.chart.add_yaxis(
                "benchmark",
                [benchmark] * data.shape[0],
                markline_opts=opts.MarkLineOpts(data=[opts.MarkLineItem(type_="average")])
            )

        x_name = x_name if x_name else self.axis[0][0]
        self.chart.set_global_opts(
            title_opts=opts.TitleOpts(title=title, subtitle=subtitle, pos_left="5%", pos_top="5%", item_gap=5, padding=[5, 10]),
            tooltip_opts=opts.TooltipOpts(trigger="item", formatter="{a} <br/>{b} : {c}"),
            legend_opts=opts.LegendOpts(pos_left="5%", pos_top="15%", orient="horizontal", item_width=30, item_height=15, item_gap=20, padding=[10, 5, 0, 5]),
            xaxis_opts=opts.AxisOpts(type_="category", boundary_gap=False, name=x_name),
            yaxis_opts=opts.AxisOpts(
                name=y_name,
                splitline_opts=opts.SplitLineOpts(is_show=True),
                is_scale=True,
            ),
        )


class EMap(EChart):
    """ pyecharts Map object """

    def __init__(self, title, subtitle, citys, values, maptype="china", min_=0, max_=100) -> None:
        self.chart = Map() \
            .add(title, [list(z) for z in zip(citys, values)], maptype) \
            .set_global_opts(
                title_opts=opts.TitleOpts(title=subtitle),
                visualmap_opts=opts.VisualMapOpts(max_=max_, min_=min_)
            )


class EFunnel(EChart):
    """ pyecharts Funnel object """
    def __init__(self, title, process, values):
        self.chart = Funnel() \
            .add('', [list(z) for z in zip(process, values)]) \
            .set_global_opts(title_opts=opts.TitleOpts(title=title))


class EPage(EChart):
    """ pyecharts Page object """
    def __init__(self, dynamic=False) -> None:
        if dynamic:
            self.chart = Page(layout=Page.DraggablePageLayout)
        else:
            self.chart = Page()

    def add(self, *echarts):
        for c in echarts:
            self.chart.add(c.chart)


class ETree(EChart):
    """ pyecharts Tree object """
    def __init__(self, data, title, subtitle):
        self.data = data
        self.chart = (
            Tree(init_opts=opts.InitOpts(width="1800px", height="1000px"))
            .add(
                series_name="",
                data=[data],
                orient="TB",
                symbol="rect",
                symbol_size=20,
                initial_tree_depth=5,
                is_roam=True,
                edge_shape="polyline",
                edge_fork_position="30%",
                itemstyle_opts=opts.ItemStyleOpts(border_width=1, border_radius=8),
                label_opts=opts.LabelOpts(position="inside", vertical_align="middle"),
            )
            .set_global_opts(title_opts=opts.TitleOpts(title=title, subtitle=subtitle))
        )
