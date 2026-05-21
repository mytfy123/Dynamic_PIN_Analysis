import streamlit as st
import pandas as pd
import re
from datetime import datetime, timedelta

# 页面配置
st.set_page_config(page_title="动销分析系统", layout="wide")

# ==================== 工具函数 ====================

def clean_dataframe(df, barcode_col):
    """清洗数据：去除无效数据"""
    df_clean = df.copy()
    df_clean = df_clean.dropna(subset=[barcode_col])
    df_clean[barcode_col] = df_clean[barcode_col].astype(str).str.strip()
    df_clean = df_clean[df_clean[barcode_col] != '']
    return df_clean

def parse_specification(name):
    """从商品名称中提取规格数量"""
    name = str(name)
    if "*" in name:
        last_part = name.split("*")[-1]
    else:
        return 1
    match = re.findall(r'(\d+)', last_part)
    return int(match[0]) if match else 1

def get_base_name(name):
    """获取商品基础名称（去除规格部分）"""
    return re.sub(r'[*xX×]\d+', '', str(name)).strip()

# ==================== 页面1: 商品分类分析 ====================

def page1_classification_analysis():
    st.title("📊 商品数据分类分析")

    # 文件上传
    st.sidebar.header("📁 数据文件上传")
    sales_file = st.sidebar.file_uploader("商品销售统计", type=['xlsx'])
    product_file = st.sidebar.file_uploader("商品资料", type=['xlsx'])
    assembly_file = st.sidebar.file_uploader("组装拆分", type=['xlsx'])

    # 分类条件设置
    st.sidebar.header("⚙️ ABC分类条件")

    st.sidebar.subheader("新品分类")
    new_a_threshold = st.sidebar.number_input("新品A类销量阈值", min_value=1, value=50)
    new_b_threshold = st.sidebar.number_input("新品B类销量阈值", min_value=1, value=5)

    st.sidebar.subheader("老品分类")
    old_a_percent = st.sidebar.slider("老品A类分位数百分比", 1, 50, 10)
    old_b_percent = st.sidebar.slider("老品B类分位数百分比", 50, 90, 60)

    if st.sidebar.button("开始分析"):
        if not all([sales_file, product_file, assembly_file]):
            st.error("请上传所有必需的数据文件！")
            return

        with st.spinner("正在读取数据..."):
            try:
                sales_df = pd.read_excel(sales_file, dtype={'商品条码': str})
                product_df = pd.read_excel(product_file, dtype={'条码': str})
                assembly_df = pd.read_excel(assembly_file, dtype={'大件商品条码': str, '小件商品条码': str})

                st.success(f"数据加载完成！销售统计: {len(sales_df)}行, 商品资料: {len(product_df)}行, 组装拆分: {len(assembly_df)}行")

                # 清洗数据
                sales_df = clean_dataframe(sales_df, '商品条码')
                product_df = clean_dataframe(product_df, '条码')
                assembly_df = clean_dataframe(assembly_df, '大件商品条码')
                assembly_df = clean_dataframe(assembly_df, '小件商品条码')

                # 合并数据
                sales_selected = sales_df[['商品名称', '商品条码', '商品分类', '现有库存', '销售数量']]
                product_selected = product_df[['条码', '进货价（必填）', '销售价（必填）', '库存上限', '库存下限', '创建日期', '保质期']]
                product_selected = product_selected.rename(columns={
                    '条码': '商品条码',
                    '进货价（必填）': '进货价',
                    '销售价（必填）': '销售价'
                })

                merged_df = pd.merge(sales_selected, product_selected, on='商品条码', how='left')

                # 标记组装拆分商品
                big_codes = set(assembly_df['大件商品条码'].astype(str))
                small_codes = set(assembly_df['小件商品条码'].astype(str))
                all_assembly_barcodes = big_codes | small_codes
                merged_df['组装拆分类型'] = merged_df['商品条码'].apply(
                    lambda x: '组装拆分商品' if str(x) in all_assembly_barcodes else '无组装拆分商品'
                )

                # 计算规格数量和基础名称
                merged_df['规格数量'] = merged_df['商品名称'].apply(parse_specification)
                merged_df['基础名称'] = merged_df['商品名称'].apply(get_base_name)

                # 计算最小单位销量和库存
                merged_df['最小单位销量'] = merged_df['销售数量'] / merged_df['规格数量']
                merged_df['最小单位库存'] = merged_df['现有库存'] / merged_df['规格数量']

                # 按基础名称汇总
                summary_df = merged_df.groupby(['基础名称', '商品条码', '商品分类']).agg({
                    '最小单位销量': 'sum',
                    '最小单位库存': 'sum',
                    '进货价': 'first',
                    '销售价': 'first',
                    '组装拆分类型': 'first'
                }).reset_index()
                summary_df = summary_df.rename(columns={'最小单位销量': '最小单位总销量', '最小单位库存': '最小单位总库存'})

                # 判断新品/老品
                summary_df['创建日期'] = pd.to_datetime(product_df['创建日期'], errors='coerce')
                reference_date = datetime.now() - timedelta(days=90)
                summary_df['新品/老品'] = summary_df['创建日期'].apply(
                    lambda x: '新品' if pd.notna(x) and x >= reference_date else '老品'
                )

                # ABC分类
                def classify_abc(row):
                    if row['新品/老品'] == '新品':
                        if row['最小单位总销量'] >= new_a_threshold:
                            return 'A类'
                        elif row['最小单位总销量'] > new_b_threshold:
                            return 'B类'
                        else:
                            return 'C类'
                    else:
                        total_sales = row['最小单位总销量']
                        if total_sales <= 0:
                            return 'C类'
                        a_threshold = total_sales * old_a_percent / 100
                        b_threshold = total_sales * old_b_percent / 100
                        # 这里需要根据实际分位数重新计算
                        return '待定'

                # 根据老品销量分位数分类
                old_products = summary_df[summary_df['新品/老品'] == '老品'].copy()
                if len(old_products) > 0:
                    a_percentile = old_products['最小单位总销量'].quantile(old_a_percent / 100)
                    b_percentile = old_products['最小单位总销量'].quantile(old_b_percent / 100)

                    def classify_old(row):
                        sales = row['最小单位总销量']
                        if sales >= a_percentile:
                            return 'A类'
                        elif sales >= b_percentile:
                            return 'B类'
                        else:
                            return 'C类'

                    old_products['ABC分类'] = old_products.apply(classify_old, axis=1)
                else:
                    old_products['ABC分类'] = '待定'

                new_products = summary_df[summary_df['新品/老品'] == '新品'].copy()

                def classify_new(row):
                    if row['最小单位总销量'] >= new_a_threshold:
                        return 'A类'
                    elif row['最小单位总销量'] > new_b_threshold:
                        return 'B类'
                    else:
                        return 'C类'

                new_products['ABC分类'] = new_products.apply(classify_new, axis=1)

                result_df = pd.concat([new_products, old_products], ignore_index=True)

                # 添加观察期标记
                result_df['是否观察期商品'] = result_df['ABC分类'].apply(
                    lambda x: '观察期商品' if x == 'C类' else '非观察期商品'
                )

                # 计算毛利
                result_df['毛利'] = (result_df['销售价'] - result_df['进货价']) * result_df['最小单位总销量']
                result_df['毛利率'] = ((result_df['销售价'] - result_df['进货价']) / result_df['销售价'] * 100).round(2)

                st.success("分析完成！")

                # 显示统计
                col1, col2, col3 = st.columns(3)
                with col1:
                    st.metric("商品总数", len(result_df))
                with col2:
                    st.metric("A类商品", len(result_df[result_df['ABC分类'] == 'A类']))
                with col3:
                    st.metric("观察期商品", len(result_df[result_df['是否观察期商品'] == '观察期商品']))

                col4, col5, col6 = st.columns(3)
                with col4:
                    st.metric("B类商品", len(result_df[result_df['ABC分类'] == 'B类']))
                with col5:
                    st.metric("C类商品", len(result_df[result_df['ABC分类'] == 'C类']))
                with col6:
                    st.metric("新品数量", len(result_df[result_df['新品/老品'] == '新品']))

                # 显示结果表格
                st.dataframe(result_df)

                # 下载按钮
                csv = result_df.to_csv(index=False).encode('utf-8-sig')
                st.download_button(
                    "📥 下载分析结果",
                    csv,
                    "商品分类分析结果.csv",
                    "text/csv",
                    key='download-csv'
                )

            except Exception as e:
                st.error(f"分析出错: {str(e)}")

# ==================== 页面2: 观察期商品分析 ====================

def page2_observation_analysis():
    st.title("🔍 观察期商品分析")

    st.sidebar.header("📁 数据文件")
    current_file = st.sidebar.file_uploader("当月商品分类分析结果", type=['xlsx'])
    last_file = st.sidebar.file_uploader("上月商品分类分析结果(可选)", type=['xlsx'])

    st.sidebar.header("⚙️ 分析条件")
    sales_zero淘汰 = st.sidebar.checkbox("销量=0标记为淘汰商品", value=True)
    low_sales_min = st.sidebar.number_input("低销量区间最小值", min_value=1, value=1)
    low_sales_max = st.sidebar.number_input("低销量区间最大值", min_value=2, value=5)
    shelf_life_ratio = st.sidebar.slider("保质期判断系数", 0.1, 1.0, 0.5, 0.1)

    if st.sidebar.button("开始分析"):
        if not current_file:
            st.error("请上传当月商品分类分析结果文件！")
            return

        with st.spinner("正在分析..."):
            try:
                current_df = pd.read_excel(current_file, dtype={'商品条码': str})

                if last_file:
                    last_df = pd.read_excel(last_file, dtype={'商品条码': str})
                    last_observation_df = last_df[last_df['是否观察期商品'] == '观察期商品'].copy()

                    if len(last_observation_df) > 0:
                        merged_df = pd.merge(
                            last_observation_df[['商品条码', '商品名称', '商品分类', '最小单位总销量']],
                            current_df[['商品条码', '最小单位总销量', '最小单位总库存', '保质期']],
                            on='商品条码',
                            how='left',
                            suffixes=('_last', '_current')
                        )

                        merged_df['当前销量'] = merged_df['最小单位总销量_current'].fillna(0).astype(int)

                        def classify_product(row):
                            sales = row['当前销量']
                            stock = row['最小单位总库存'] if pd.notna(row['最小单位总库存']) else 0
                            shelf_life = row['保质期']

                            if sales == 0:
                                return '淘汰商品'
                            elif low_sales_min <= sales < low_sales_max:
                                if pd.isna(shelf_life) or shelf_life == '' or shelf_life == 0:
                                    return '长尾商品'
                                else:
                                    shelf_life_days = float(shelf_life)
                                    shelf_life_months = shelf_life_days / 30

                                    if stock == 0:
                                        return '淘汰商品'
                                    elif stock > 0 and sales > 0:
                                        stock_sales_ratio = stock / sales
                                        if stock_sales_ratio >= shelf_life_months * shelf_life_ratio:
                                            return '淘汰商品'
                                        else:
                                            return '长尾商品'
                                    else:
                                        return '长尾商品'
                            else:
                                return '正常商品'

                        merged_df['处理建议'] = merged_df.apply(classify_product, axis=1)

                        st.success("分析完成！")

                        # 统计
                        st.subheader("📊 分析结果统计")
                        col1, col2, col3 = st.columns(3)
                        with col1:
                            st.metric("淘汰商品", len(merged_df[merged_df['处理建议'] == '淘汰商品']))
                        with col2:
                            st.metric("长尾商品", len(merged_df[merged_df['处理建议'] == '长尾商品']))
                        with col3:
                            st.metric("正常商品", len(merged_df[merged_df['处理建议'] == '正常商品']))

                        st.dataframe(merged_df)

                        csv = merged_df.to_csv(index=False).encode('utf-8-sig')
                        st.download_button(
                            "📥 下载分析结果",
                            csv,
                            "观察期商品分析结果.csv",
                            "text/csv",
                            key='download-observation'
                        )
                    else:
                        st.info("上月没有观察期商品")
                else:
                    # 仅分析当前月
                    current_df['处理建议'] = '待分析'

                    st.success("已加载当月数据，请上传上月数据进行对比分析")

                    st.dataframe(current_df)

            except Exception as e:
                st.error(f"分析出错: {str(e)}")

# ==================== 页面3: 使用说明 ====================

def page3_instructions():
    st.title("📖 使用说明")

    st.markdown("""
    ## 动销分析系统使用指南

    ### 功能概述
    本系统包含两个主要分析模块：
    1. **商品分类分析** - 对商品进行ABC分类，识别观察期商品
    2. **观察期商品分析** - 对上期观察期商品进行跟进分析

    ### 页面1: 商品数据分类分析

    #### 上传文件
    - **商品销售统计**: 包含商品名称、商品条码、商品分类、现有库存、销售数量
    - **商品资料**: 包含条码、进货价、销售价、库存上下限、创建日期、保质期
    - **组装拆分**: 包含大件商品条码、小件商品条码

    #### 分类条件
    - **新品A类阈值**: 新品销量达到此值则为A类
    - **新品B类阈值**: 新品销量大于此值（但小于A类阈值）为B类，否则为C类
    - **老品分位数**: 按销量分位数划分A、B、C类

    ### 页面2: 观察期商品分析

    #### 分析逻辑
    - 销量=0 → 淘汰商品
    - 低销量区间 → 根据保质期和库存判断
    - 其他 → 正常商品

    ### 数据文件格式
    请确保上传的Excel文件包含以下列：
    - 商品销售统计：商品名称、商品条码、商品分类、现有库存、销售数量
    - 商品资料：条码、进货价、销售价、创建日期、保质期
    """)

# ==================== 主页导航 ====================

def main():
    st.sidebar.title("🗂️ 导航")
    page = st.sidebar.radio(
        "选择功能",
        ["📊 商品分类分析", "🔍 观察期商品分析", "📖 使用说明"]
    )

    if page == "📊 商品分类分析":
        page1_classification_analysis()
    elif page == "🔍 观察期商品分析":
        page2_observation_analysis()
    else:
        page3_instructions()

if __name__ == "__main__":
    main()
